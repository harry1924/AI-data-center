"""Rebuild the ERCOT chart sheets and the self-contained research gallery."""
import argparse
import html
import json
import re
from pathlib import Path
from unicodedata import east_asian_width

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.axis import DisplayUnitsLabel, DisplayUnitsLabelList
from openpyxl.chart.data_source import (AxDataSource, NumData, NumVal, StrData,
                                         StrRef, StrVal)
from openpyxl.chart.layout import Layout, ManualLayout
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText, Text
from openpyxl.drawing.text import (CharacterProperties, Font, Paragraph,
                                    ParagraphProperties, RegularTextRun,
                                    RichTextProperties)
from openpyxl.styles import Alignment, Font as CellFont, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

BLUE, AXIS = "003296", "5B9BD5"
SOURCE = "https://www.ercot.com/files/docs/2026/11/05/Community-Impact-RFI-PUC-Update.pdf#page=7"
METH = ("ERCOT于2026-11-05披露2026年9-10月问卷初步汇总。"
        "收到433份，按B-1a字段复核429项。最高档按图中原标注“>2000”显示，"
        "但原脚注称各档纳入下界，2000 MW边界以ERCOT原始记录为准。"
        "申请峰值容量不代表已通电、实际负荷或适用暂停的项目容量。")
DATA = [("<50", 43, 1.5), ("50-75", 143, 9.8), ("75-200", 47, 7.2),
        ("200-500", 89, 31.7), ("500-1000", 74, 62.7),
        ("1000-2000", 25, 38.3), (">2000", 8, 26.2)]
CHARTS = [
    dict(id="ercot-capacity", order="P03a", sheet="ERCOT申请容量", title="ERCOT问卷申请接入峰值容量（按MW分档）",
         unit="GW", series="容量", column=2, upper=70, step=10, digits=1,
         note="75 MW及以上各档合计166.1 GW，占已复核样本申请峰值容量的93.6%。"),
    dict(id="ercot-count", order="P03b", sheet="ERCOT申请数量", title="ERCOT问卷申请接入负荷数量（按MW分档）",
         unit="项", series="数量", column=1, upper=160, step=20, digits=0,
         note="已复核样本429项，其中75 MW及以上243项。50-75 MW档有143项。"),
]


def _properties(size, align=None, **kwargs):
    font = CharacterProperties(sz=int(100 * size), b=False, solidFill=BLUE,
                               latin=Font(typeface="Arial"), ea=Font(typeface="微软雅黑"))
    return ParagraphProperties(defRPr=font, algn=align, **kwargs)


def _rich(size, value=None, align=None):
    paragraph_properties = _properties(size, align)
    runs = [] if value is None else [RegularTextRun(rPr=paragraph_properties.defRPr, t=value)]
    return RichText(bodyPr=RichTextProperties(rot=0, vert="horz"),
                    p=[Paragraph(pPr=paragraph_properties, r=runs)])


def add_workbook_charts(workbook):
    for spec in CHARTS:
        sheet = workbook.create_sheet(spec["sheet"])
        sheet.sheet_view.showGridLines = False
        sheet.sheet_view.zoomScale = 100
        sheet.append(["申请峰值分档（MW）", f'{spec["series"]}（{spec["unit"]}）'])
        for key, *values in DATA:
            sheet.append([key, values[spec["column"] - 1]])
        sheet.column_dimensions["A"].width = 23
        sheet.column_dimensions["B"].width = 16
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor=BLUE)
            cell.font = CellFont(name="微软雅黑", bold=True, color="FFFFFF")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.row_dimensions[1].height = 30
        for row in sheet.iter_rows(min_row=2, max_row=8, min_col=2, max_col=2):
            row[0].number_format = "0.0" if spec["digits"] else "0"
        sheet.append(["全部分档合计", "=SUM(B2:B8)"])
        sheet.append(["75 MW及以上合计", "=SUM(B4:B8)"])
        sheet.append(["75 MW及以上占比", "=B10/B9"])
        sheet["B11"].number_format = "0.0%"
        for row in (9, 10):
            sheet.cell(row, 2).number_format = "0.0" if spec["digits"] else "0"

        chart = BarChart()
        chart.title = spec["title"]
        chart.title.tx.rich = _rich(9.6, spec["title"], "ctr")
        chart.title.txPr = _rich(9.6)
        chart.type = "col"
        chart.grouping = "clustered"
        chart.gapWidth = 42
        chart.legend = None
        chart.width, chart.height = 12, 8
        chart.visible_cells_only = True
        chart.graphical_properties = GraphicalProperties(solidFill="FFFFFF")
        chart.graphical_properties.line.noFill = True
        chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=8), titles_from_data=True)
        source_ref = Reference(sheet, min_col=1, min_row=2, max_row=8)
        series = chart.series[0]
        series.cat = AxDataSource(strRef=StrRef(f=str(source_ref), strCache=StrData(
            ptCount=len(DATA), pt=[StrVal(idx=i, v=r[0]) for i, r in enumerate(DATA)])))
        series.val.numRef.numCache = NumData(formatCode="0.0" if spec["digits"] else "0",
            ptCount=len(DATA), pt=[NumVal(idx=i, v=r[spec["column"]]) for i, r in enumerate(DATA)])
        series.tx.strRef.strCache = StrData(ptCount=1, pt=[StrVal(idx=0, v=sheet["B1"].value)])
        series.graphicalProperties.solidFill = BLUE
        series.graphicalProperties.line.noFill = True
        for axis in (chart.x_axis, chart.y_axis):
            axis.majorTickMark = "out"
            axis.minorTickMark = "none"
            axis.delete = False
            axis.spPr = GraphicalProperties()
            axis.spPr.line.solidFill = AXIS
            axis.spPr.line.width = 9525
            axis.txPr = _rich(8)
        chart.x_axis.tickLblPos = "low"
        chart.y_axis.majorGridlines = None
        chart.y_axis.scaling.min, chart.y_axis.scaling.max = 0, spec["upper"]
        chart.y_axis.majorUnit = spec["step"]
        chart.y_axis.numFmt = "0"
        chart.y_axis.dispUnits = DisplayUnitsLabelList(custUnit=1, dispUnitsLbl=DisplayUnitsLabel(
            layout=Layout(manualLayout=ManualLayout(xMode="edge", yMode="edge", x=0.012, y=0.117)),
            tx=Text(rich=_rich(8, spec["unit"], "ctr")), txPr=_rich(8)))
        chart.layout = Layout(manualLayout=ManualLayout(
            layoutTarget="inner", xMode="edge", yMode="edge", x=0.083, y=0.162, w=0.89, h=0.685))
        sheet.page_setup.orientation = "landscape"
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 1
        sheet.add_chart(chart, "D2")
    return workbook


def add_policy_matrix(workbook, slides):
    """Keep the slide and gallery policy matrices editable in their shared workbook."""
    sheet = workbook.create_sheet("政策图表")
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = 100
    sheet.freeze_panes = "A3"
    widths = (31, 56, 56)
    for col, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(col)].width = width
    for slide in slides:
        if not slide["headers"] or not slide["rows"]:
            continue
        col_count = len(slide["headers"])
        title_row = sheet.max_row + (0 if sheet.cell(1, 1).value is None else 2)
        for col in range(1, col_count + 1):
            cell = sheet.cell(title_row, col)
            cell.fill = PatternFill("solid", fgColor=BLUE)
        title = sheet.cell(title_row, 1, f'{slide["id"]}  {slide["caption"]}')
        title.font = CellFont(name="微软雅黑", size=12, bold=True, color="FFFFFF")
        title.alignment = Alignment(vertical="center")
        sheet.merge_cells(start_row=title_row, start_column=1, end_row=title_row, end_column=col_count)
        sheet.row_dimensions[title_row].height = 28

        for number, row in enumerate([slide["headers"], *slide["rows"]], title_row + 1):
            header = number == title_row + 1
            lines = 1
            for col, value in enumerate(row, 1):
                cell = sheet.cell(number, col, value)
                cell.font = CellFont(name="微软雅黑", size=10, bold=header, color=BLUE)
                fill = "DCEAF8" if header else "F0F6FC" if (number - title_row) % 2 else "FFFFFF"
                cell.fill = PatternFill("solid", fgColor=fill)
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                length = sum(2 if east_asian_width(char) in "FWA" else 1 for char in str(value))
                lines = max(lines, 1 + length // (widths[col - 1] - 5))
            sheet.row_dimensions[number].height = max(24, 17 * lines + 6)
        end_row = title_row + 1 + len(slide["rows"])
        table = Table(displayName='Policy' + slide["id"],
                      ref=f"A{title_row + 1}:{get_column_letter(col_count)}{end_row}")
        table.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
        sheet.add_table(table)
    sheet.page_setup.orientation = "landscape"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    return sheet


def _escape(value):
    return html.escape(str(value), quote=True)


def _text(x, y, label, role="", anchor="middle"):
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" data-chart-role="{role}">{_escape(label)}</text>'


def _line(x1, y1, x2, y2, role="tick"):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" data-chart-role="{role}"/>'


def _bars(spec):
    left, right, bottom, top = 48, 593, 361, 68
    drawing = [_text(300, 21, spec["title"], "title"),
               _text(21, 48, spec["unit"]),
               _line(left, top, left, bottom, "axis"), _line(left, bottom, right, bottom, "axis")]
    span = (right - left) / len(DATA)
    for v in range(0, spec["upper"] + 1, spec["step"]):
        y = round(bottom - (bottom - top) * v / spec["upper"], 2)
        drawing += [_line(left - 5, y, left, y), _text(left - 9, y + 4.8, v, anchor="end")]
    for i, row in enumerate(DATA):
        key, value = row[0], row[spec["column"]]
        x = round(left + (i + 0.5) * span, 2)
        height = round((bottom - top) * value / spec["upper"], 2)
        drawing += [f'<rect x="{x - 25}" y="{bottom-height}" width="50" height="{height}" fill="#{BLUE}" />',
                    _line(x, bottom, x, bottom + 5), _text(x, 393, key)]
    return ''.join(drawing)


def _wrapped_lines(value, width):
    lines = []
    for paragraph in str(value).split("\n"):
        line = ""
        used = 0
        tokens = []
        for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9./%+-]*|.", paragraph):
            if token in "，。、；：！？）" and tokens:
                tokens[-1] += token
            else:
                tokens.append(token)
        for token in tokens:
            advance = sum(14.2 if east_asian_width(char) in "FWA" else 9 for char in token)
            if line and used + advance > width:
                lines.append(line.rstrip())
                line, used = "", 0
            line += token if line else token.lstrip()
            used += advance
        lines.append(line.rstrip())
    return lines


def _policy_svg(item):
    default_widths = [136, 225, 225] if len(item["headers"]) == 3 else [586 / len(item["headers"])] * len(item["headers"])
    columns = item.get("widths", default_widths)
    top = 42
    values = [_text(300, 21, item["title"], "title")]
    rows = [[_wrapped_lines(field, columns[j] - 17) for j, field in enumerate(row)]
            for row in [item["headers"], *item["rows"]]]
    base_heights = [16 * max(map(len, fields)) for fields in rows]
    padding = min(30, (387 - top - sum(base_heights)) // len(rows))
    if padding < 6:
        raise ValueError(f'表格超过600×400画布 {item["id"]}')
    for i, (fields, base_height) in enumerate(zip(rows, base_heights)):
        height = base_height + padding
        fill = "#DCEAF8" if i == 0 else "#F0F6FC" if i % 2 == 0 else "#FFFFFF"
        values.append(f'<rect x="7" y="{top}" width="586" height="{height}" fill="{fill}" />')
        for j, lines in enumerate(fields):
            x = 13 + sum(columns[:j])
            ceiling = x + columns[j] - 8
            for k, line in enumerate(lines):
                text = _text(x, top + padding / 2 + 12 + k * 16, line, anchor="start")
                values.append(text.replace("<text ", f'<text data-column-right="{ceiling}" '))
        top += height
    values.append(_line(7, top, 593, top, "axis"))
    return ''.join(values)


def build_gallery(path, policy_cards=()):
    template = Path(__file__).with_name("gallery_template.html").read_text(encoding="utf-8")
    cards = []
    for item in sorted([*policy_cards, *CHARTS], key=lambda item: item.get("order", item["id"])):
        is_policy = "headers" in item
        drawing = _policy_svg(item) if is_policy else _bars(item)
        body = ("" if is_policy else METH + " 横轴按申请峰值（MW）分档。")
        source_label = item.get("source_label", "ERCOT社区影响问卷初步汇总第7页")
        url = item.get("source", SOURCE)
        # Policy tables can cite several sources in a single plain-text field.
        citations = (f'<a href="{_escape(url)}">{_escape(source_label)}</a>' if url.startswith(("http://", "https://")) and " " not in url
                     else _escape(url))
        cards.append(f'''<article id="{_escape(item["id"])}" class="card">
<p class="location">{("政策与项目" if is_policy else "得州并网与通电")}</p>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" data-report-chart="" aria-label="{_escape(item["title"])}">{drawing}</svg>
<p class="source">资料来源：{citations}、申万宏源研究</p>
<p class="finding">{_escape(item["note"])}</p>
<div class="actions"><button data-action="download">下载 PNG</button><button data-action="copy">复制图片</button><output aria-live="polite"></output></div>
<details><summary>口径说明</summary><p>{_escape(body or item.get("method", "仅列已核对的窗口内决定，监管环节按机构权限区分。"))}</p></details>
</article>''')
    Path(path).write_text(template.replace("%%CARDS%%", "\n".join(cards)), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path)
    parser.add_argument("--html", type=Path)
    parser.add_argument("--policies", type=Path)
    args = parser.parse_args()
    if args.workbook:
        workbook = Workbook()
        workbook.active.title = "来源说明"
        workbook.active.sheet_view.showGridLines = False
        workbook.active.sheet_view.zoomScale = 100
        workbook.active.append(["发布机构", "发布日期", "观测期", "官方原件", "备注"])
        workbook.active.append(["ERCOT", "2026-11-05", "2026-09至10", SOURCE, METH])
        workbook.active["D2"].hyperlink = SOURCE
        workbook.active["D2"].value = "ERCOT原始PDF第7页"
        for column, width in zip("ABCDE", (15, 16, 17, 23, 75)):
            workbook.active.column_dimensions[column].width = width
        workbook.active["E2"].alignment = Alignment(wrap_text=True, vertical="center")
        workbook.active.row_dimensions[2].height = 48
        workbook.active.page_setup.orientation = "landscape"
        workbook.active.sheet_properties.pageSetUpPr.fitToPage = True
        workbook.active.page_setup.fitToWidth = 1
        workbook.active.page_setup.fitToHeight = 1
        add_workbook_charts(workbook).save(args.workbook)
    if args.html:
        policies = json.loads(args.policies.read_text(encoding="utf-8")) if args.policies else []
        build_gallery(args.html, policies)


if __name__ == "__main__":
    main()
