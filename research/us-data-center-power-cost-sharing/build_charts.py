"""Build the offline chart gallery and editable Excel from the common model JSON."""
import json
import math
import re
import sys
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from pathlib import Path

import xlsxwriter

from chart_presentation import AXIS, BLUE, CHINESE_FONT, LATIN_FONT, styled_charts

FONT = CHINESE_FONT
CHART_TEXT = {"name": LATIN_FONT, "size": 8, "color": BLUE, "bold": False}
BASE = Path(__file__).resolve().parent
SOURCE = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "model.json"
MODEL = json.loads(SOURCE.read_text(encoding="utf-8"))
CHARTS = styled_charts(MODEL)


def cell(ws, row, col, value, fmt=None):
    if isinstance(value, dict):
        ws.write_formula(row, col, value["formula"], fmt, value["value"] if value["value"] is not None else "#N/A")
    elif value is None:
        ws.write_formula(row, col, "=NA()", fmt, "#N/A")
    elif isinstance(value, str) and value.startswith("="):
        ws.write_formula(row, col, value, fmt)
    else:
        ws.write(row, col, value, fmt)


def vertical_bounds(spec):
    if spec.get("type") == "waterfall":
        values = [sum(n or 0 for n in category) for category in zip(*(s["values"] for s in spec["series"]))]
        values = [0, max(values) * 1.13]
    else:
        values = [n for series in spec["series"] for n in series["values"] if n is not None]
    if spec.get("type", "line") != "line":
        values.append(0)
    low, high = min(values), max(values)
    target = ((high - low) or abs(high) * .2 or 1) / 5
    power = 10 ** math.floor(math.log10(target))
    step = next(factor * power for factor in (1, 2, 2.5, 5, 10) if factor * power >= target)
    low, high = math.floor(low / step) * step, math.ceil(high / step) * step
    return {"min": low, "max": high if high != low else low + step, "major_unit": step}


def precision(step):
    return next(n for n in range(9) if abs(step * 10**n - round(step * 10**n)) < 1e-8)


def chart_layout(spec):
    bounds = vertical_bounds(spec)
    digits = precision(bounds["major_unit"])
    max_tick_chars = max(len(f'{bounds[key]:.{digits}f}') for key in ("min", "max"))
    max_tick_width = max_tick_chars * 5.7 / 454
    unit_width = sum(10.5 if ord(char) >= 0x3000 else 5.7 for char in spec["display_unit"]) / 454
    tick_padding = .020
    left = .024 + max(max_tick_width, (unit_width + max_tick_width) / 2) + tick_padding
    top = .28 if spec["id"] in {"P05", "P07"} else .22
    return {
        "plot": {"x": left, "y": top, "width": .99-left, "height": .90-top},
        "unit_position": (left - tick_padding - (max_tick_width + unit_width) / 2, top - .073),
        "digits": digits,
    }


def workbook():
    with xlsxwriter.Workbook(BASE / "模型.xlsx") as book:
        book.set_properties({"title": "美国数据中心电力成本分摊测算"})
        header = book.add_format({"bold": True, "bg_color": "#D9EAF7", "text_wrap": True, "font_name": FONT})
        body = book.add_format({"font_name": FONT, "num_format": "0.####"})
        wrapped = book.add_format({"font_name": FONT, "text_wrap": True, "valign": "top"})
        for sheet in MODEL["sheets"]:
            ws = book.add_worksheet(sheet["name"])
            ws.freeze_panes(1, 1)
            ws.set_column(0, 0, 32)
            ws.set_column(1, len(sheet["rows"][0]) - 1, 21)
            if sheet["name"] == "ReturnDisclosures":
                ws.set_column("E:E", 44)
                ws.set_column("F:F", 52)
                ws.set_column("G:G", 29)
            ws.set_row(0, 36)
            ws.set_landscape()
            ws.fit_to_pages(1, 0)
            ws.repeat_rows(0)
            for row, records in enumerate(sheet["rows"]):
                for col, value in enumerate(records):
                    cell(ws, row, col, value, header if row == 0 else wrapped if isinstance(value, str) and len(value) > 20 else body)
                if row and any(isinstance(value, str) and len(value) > 20 for value in records):
                    ws.set_row(row, 36)
        for spec in CHARTS:
            ws = book.add_worksheet(spec["id"])
            ws.set_column("A:A", 20)
            ws.set_column("B:L", 17)
            ws.set_row(0, 32)
            ws.write_row(0, 0, ["情景或年度"] + [s["name"] for s in spec["series"]], header)
            stored_labels = spec["labels"] if spec.get("tick_suffix") else spec.get("tick_labels", spec["labels"])
            for row, label in enumerate(stored_labels, 1):
                ws.write(row, 0, label, body)
                for col, series in enumerate(spec["series"], 1):
                    value = series["values"][row - 1]
                    if series.get("formulas"):
                        value = {"formula": series["formulas"][row - 1], "value": value}
                    cell(ws, row, col, value, body)
            last = len(spec["labels"])
            category_col = 0
            interval = spec.get("tick_step", 1)
            suffix = spec.get("tick_suffix", "")
            if interval > 1 or suffix:
                category_col = len(spec["series"]) + 1
                ws.write(0, category_col, "图轴显示标签", header)
                for index, text in enumerate(spec["labels"]):
                    if index % interval == 0 or index == last - 1:
                        formula = f'=A{index + 2}&"{suffix}"' if suffix else f"=A{index + 2}"
                        ws.write_formula(index + 1, category_col, formula, body, text + suffix)
                    else:
                        ws.write_formula(index + 1, category_col, '=""', body, "")
            chart_type = "line" if spec.get("type", "line") == "line" else "column"
            waterfall = spec.get("type") == "waterfall"
            chart = book.add_chart({"type": chart_type, **({"subtype": "stacked"} if waterfall else {})})
            labels_by_series = {}
            if waterfall:
                label_column = len(spec["series"]) + 1
                label_letter = xlsxwriter.utility.xl_col_to_name(label_column)
                ws.write(0, label_column, "图内金额", header)
                for annotation in spec["annotations"]:
                    index = annotation["index"]
                    col = max((c for c, series in enumerate(spec["series"], 1)
                              if series["values"][index] and not series.get("hidden")), default=len(spec["series"]))
                    formula = f'="{annotation.get("prefix", "")}"&TEXT({annotation["label_formula"][1:]},"0.00")'
                    ws.write_formula(index + 1, label_column, formula, body, annotation["text"])
                    custom = labels_by_series.setdefault(col, [{"delete": True} for _ in spec["labels"]])
                    custom[index] = {"formula": f"={ws.name}!${label_letter}${index + 2}",
                                     "data": [annotation["text"]]}
            for col, series in enumerate(spec["series"], 1):
                color = series["color"]
                opts = {"name": [ws.name, 0, col], "categories": [ws.name, 1, category_col, last, category_col],
                        "values": [ws.name, 1, col, last, col]}
                if chart_type == "line":
                    line = {"color": color, "width": 1.5}
                    if series.get("dash"):
                        line["dash_type"] = "dash"
                    opts["line"] = line
                    if series.get("marker"):
                        opts["marker"] = {"type": series["marker"], "size": 3,
                                          "border": {"color": BLUE, "width": .4}, "fill": {"color": color}}
                else:
                    fill = {"none": True} if series.get("hidden") else {"color": color}
                    opts.update(fill=fill, border={"none": True}, gap=47 if waterfall else 35)
                    if col in labels_by_series:
                        opts["data_labels"] = {"custom": labels_by_series[col], "position": "inside_end",
                                               "fill": {"color": "white"},
                                               "font": CHART_TEXT}
                chart.add_series(opts)
            layout = chart_layout(spec)
            chart.set_title({"name": spec["title"], "name_font": {**CHART_TEXT, "size": 9.6}})
            hidden_series = [i for i, series in enumerate(spec["series"]) if series.get("hidden")]
            chart.set_legend({"position": "top", "font": CHART_TEXT, "delete_series": hidden_series}
                             if len(spec["series"]) - len(hidden_series) > 1 else {"none": True})
            axis = {"major_tick_mark": "outside", "line": {"color": AXIS, "width": .75},
                    "num_font": CHART_TEXT, "major_gridlines": {"visible": False}}
            x_axis = {**axis, "label_position": "low", "num_font": {**CHART_TEXT, "rotation": 0}}
            chart.set_x_axis(x_axis)
            digits = layout["digits"]
            chart.set_y_axis({**axis, **vertical_bounds(spec), "num_format_linked": False,
                              "num_format": "0" + ("." + "0" * digits if digits else "")})
            chart.set_plotarea({"layout": layout["plot"], "border": {"none": True}})
            chart.show_blanks_as("gap")
            chart.set_chartarea({"border": {"none": True}})
            chart.set_size({"width": 120 * 96 / 25.4, "height": 80 * 96 / 25.4})
            ws.insert_chart("H2", chart)
            ws.set_landscape()
            ws.fit_to_pages(1, 1)
            ws.print_area(0, 0, max(last + 7, 18), 11)
        sources = book.add_worksheet("来源说明")
        sources.set_column("A:A", 10)
        sources.set_column("B:C", 35)
        sources.set_column("D:E", 65)
        sources.set_column("F:F", 50)
        sources.set_column("G:G", 65)
        sources.freeze_panes(1, 1)
        sources.write_row(0, 0, ["图表ID", "图题", "读图口径", "来源", "链接", "图表解读", "详细口径"], header)
        for row, spec in enumerate(CHARTS, 1):
            context = "\n".join(filter(None, [spec.get("axis_context"), spec.get("device_basis"), *spec.get("definitions", [])]))
            sources.write_row(row, 0, [spec["id"], spec["title"], context, spec.get("source", ""),
                                      "\n".join(spec.get("links", [])), spec.get("conclusion", ""), spec.get("note", "")], wrapped)
            sources.set_row(row, 68)
        for ws in book.worksheets():
            ws.set_zoom(100)
            ws.hide_gridlines(2)


def native_units(payload, spec):
    """Apply native DrawingML display units and correct the missing-value caches."""
    chart_ns = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    drawing_ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    c, a = lambda name: f"{{{chart_ns}}}{name}", lambda name: f"{{{drawing_ns}}}{name}"
    root = ET.fromstring(payload)
    value_axis = root.find(f".//{c('valAx')}")
    display = ET.SubElement(value_axis, c("dispUnits"))
    ET.SubElement(display, c("custUnit"), {"val": "1"})
    label = ET.SubElement(display, c("dispUnitsLbl"))
    layout = ET.SubElement(ET.SubElement(label, c("layout")), c("manualLayout"))
    for key, value in zip(("xMode", "yMode", "x", "y"), ("edge", "edge", *chart_layout(spec)["unit_position"])):
        ET.SubElement(layout, c(key), {"val": str(value)})
    rich = ET.SubElement(ET.SubElement(label, c("tx")), c("rich"))
    ET.SubElement(rich, a("bodyPr"), {"rot": "0", "vert": "horz"})
    ET.SubElement(rich, a("lstStyle"))
    para = ET.SubElement(rich, a("p"))
    ET.SubElement(para, a("pPr"), {"algn": "ctr"})
    run = ET.SubElement(para, a("r"))
    props = ET.SubElement(run, a("rPr"), {"sz": "800", "b": "0"})
    ET.SubElement(ET.SubElement(props, a("solidFill")), a("srgbClr"), {"val": BLUE.lstrip("#")})
    ET.SubElement(props, a("latin"), {"typeface": LATIN_FONT})
    ET.SubElement(run, a("t")).text = spec["display_unit"]
    label_props = ET.SubElement(label, c("txPr"))
    ET.SubElement(label_props, a("bodyPr"), {"rot": "0", "vert": "horz"})
    ET.SubElement(label_props, a("lstStyle"))
    ET.SubElement(label_props, a("p"))
    for axis_tag in ("catAx", "valAx"):
        body = root.find(f".//{c(axis_tag)}/{c('txPr')}/{a('bodyPr')}")
        if body is not None:
            body.set("rot", "0")
            body.set("vert", "horz")
    for props_tag in ("defRPr", "rPr"):
        for props in root.iter(a(props_tag)):
            latin = props.find(a("latin"))
            if latin is not None and props.find(a("ea")) is None:
                props.insert(list(props).index(latin) + 1, ET.Element(a("ea"), {"typeface": CHINESE_FONT}))
    for series_xml, series in zip(root.findall(f".//{c('ser')}"), spec["series"]):
        cache = series_xml.find(f"./{c('val')}/{c('numRef')}/{c('numCache')}")
        if cache is None:
            continue
        missing = {i for i, value in enumerate(series["values"]) if value is None}
        for point in cache.findall(c("pt")):
            if int(point.get("idx")) in missing:
                cache.remove(point)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def fix_dimensions():
    """Write exact physical dimensions to each native chart drawing anchor."""
    source = BASE / "模型.xlsx"
    temp = BASE / "geometry.tmp"
    namespace = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
    tag = lambda name: f"{{{namespace}}}{name}"
    ET.register_namespace("xdr", namespace)
    ET.register_namespace("a", "http://schemas.openxmlformats.org/drawingml/2006/main")
    ET.register_namespace("c", "http://schemas.openxmlformats.org/drawingml/2006/chart")
    ET.register_namespace("r", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")
    with ZipFile(source) as original, ZipFile(temp, "w") as updated:
        for part in original.infolist():
            payload = original.read(part)
            part_chart = re.fullmatch(r"xl/charts/chart([0-9]+)\.xml", part.filename)
            if part_chart:
                payload = native_units(payload, CHARTS[int(part_chart[1])-1])
            elif part.filename.startswith("xl/drawings/drawing") and part.filename.endswith(".xml"):
                root = ET.fromstring(payload)
                for anchor in root.findall(tag("twoCellAnchor")):
                    anchor.tag = tag("oneCellAnchor")
                    anchor.remove(anchor.find(tag("to")))
                    anchor.insert(1, ET.Element(tag("ext"), {"cx": "4320000", "cy": "2880000"}))
                payload = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            elif re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", part.filename):
                payload = re.sub(rb"<sheetView (?![^>]*zoomScale=)", b'<sheetView zoomScale="100" ', payload)
            updated.writestr(part, payload)
    temp.replace(source)


def gallery():
    page = (BASE / "gallery-template.html").read_text(encoding="utf-8")
    data = json.dumps(CHARTS, ensure_ascii=False).replace("<", "\\u003c")
    (BASE / "图集.html").write_text(page.replace("__MODEL_JSON__", data), encoding="utf-8")


if __name__ == "__main__":
    workbook()
    fix_dimensions()
    gallery()
