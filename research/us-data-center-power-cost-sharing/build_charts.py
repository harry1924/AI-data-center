"""Build the offline chart gallery and editable Excel from the common model JSON."""
import html
import json
import math
import re
import sys
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from pathlib import Path

import xlsxwriter

COLORS = ["#0070C0", "#C00000", "#21A38C", "#7030A0", "#E38B12"]
FONT = "Microsoft YaHei"
AXIS = "#5B9BD5"
BASE = Path(__file__).resolve().parent
SOURCE = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "model.json"
MODEL = json.loads(SOURCE.read_text(encoding="utf-8"))
CHARTS = MODEL["charts"]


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
            for row, label in enumerate(spec["labels"], 1):
                ws.write(row, 0, label, body)
                for col, series in enumerate(spec["series"], 1):
                    value = series["values"][row - 1]
                    if series.get("formulas"):
                        value = {"formula": series["formulas"][row - 1], "value": value}
                    cell(ws, row, col, value, body)
            last = len(spec["labels"])
            ws.merge_range(last + 2, 0, last + 3, 4, "资料来源 " + spec.get("source", ""), wrapped)
            ws.merge_range(last + 5, 0, last + 7, 4, spec.get("note", ""), wrapped)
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
                bridge_text = " ".join(annotation["text"] for annotation in spec["annotations"])
                old, uplift, total = bridge_text.split()
                ws.merge_range("H1:L1", "", header)
                ws.write_formula("H1", f'={label_letter}2&" "&{label_letter}3&" = "&{label_letter}4',
                                 header, f"{old} {uplift} = {total}")
            for col, series in enumerate(spec["series"], 1):
                color = series.get("color", COLORS[(col - 1) % len(COLORS)])
                opts = {"name": [ws.name, 0, col], "categories": [ws.name, 1, 0, last, 0],
                        "values": [ws.name, 1, col, last, col]}
                if chart_type == "line":
                    opts.update(line={"color": color, "width": 1.6},
                                marker={"type": "circle", "size": 3, "border": {"color": color},
                                        "fill": {"color": color}})
                else:
                    fill = {"none": True} if series.get("hidden") else {"color": color}
                    opts.update(fill=fill, border={"none": True})
                    if col in labels_by_series:
                        opts["data_labels"] = {"custom": labels_by_series[col], "position": "inside_end",
                                               "font": {"name": FONT, "color": "#FFFFFF", "size": 9}}
                chart.add_series(opts)
            definitions = spec.get("definitions", [])
            chart.set_title({"name": "\n".join([spec["title"], *definitions]),
                             "name_font": {"name": FONT, "size": 9 if definitions else 12}})
            hidden_series = [i for i, series in enumerate(spec["series"]) if series.get("hidden")]
            chart.set_legend({"position": "top", "font": {"name": FONT, "size": 8 if waterfall else 9},
                              "delete_series": hidden_series}
                             if len(spec["series"]) - len(hidden_series) > 1 else {"none": True})
            axis = {"major_tick_mark": "outside", "line": {"color": AXIS},
                    "num_font": {"name": FONT, "size": 9}}
            x_axis = {**axis, "label_position": "low"}
            if spec.get("x_title"):
                x_axis.update(name=spec["x_title"], name_font={"name": FONT, "size": 9})
            tick_interval = spec.get("x_tick_interval", 3 if len(spec["labels"]) >= 10 else 1)
            if tick_interval > 1:
                x_axis["interval_unit"] = tick_interval
            chart.set_x_axis(x_axis)
            chart.set_y_axis({**axis, **vertical_bounds(spec), "name": spec["unit"], "name_font": {"name": FONT, "size": 9},
                              "num_format": "0.##", "major_gridlines": {"visible": True, "line": {"color": "#E6EDF5"}}})
            chart.set_chartarea({"border": {"none": True}})
            chart.set_size({"width": 120 * 96 / 25.4, "height": 80 * 96 / 25.4})
            ws.insert_chart("H2", chart)
            ws.set_landscape()
            ws.fit_to_pages(1, 1)
            ws.print_area(0, 0, max(last + 7, 18), 11)
        for ws in book.worksheets():
            ws.set_zoom(100)
            ws.hide_gridlines(2)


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
            if part.filename.startswith("xl/drawings/drawing") and part.filename.endswith(".xml"):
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
