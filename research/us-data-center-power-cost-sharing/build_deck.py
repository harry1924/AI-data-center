"""Build the editable presentation from the user's template and shared model."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (XL_AXIS_CROSSES, XL_CHART_TYPE, XL_LEGEND_POSITION,
                             XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK)
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from chart_presentation import (AXIS, BLUE as STYLE_BLUE, CHINESE_FONT, GREY,
                                LATIN_FONT, styled_charts)

FONT = "微软雅黑"
BLUE = RGBColor.from_string("003A70")
CHART_BLUE = RGBColor.from_string(STYLE_BLUE.lstrip("#"))
AXIS_BLUE = RGBColor.from_string(AXIS.lstrip("#"))
MARKERS = {"circle": XL_MARKER_STYLE.CIRCLE, "square": XL_MARKER_STYLE.SQUARE,
           "triangle": XL_MARKER_STYLE.TRIANGLE, "diamond": XL_MARKER_STYLE.DIAMOND}


def element(tag, **attributes):
    node = OxmlElement(tag)
    for name, value in attributes.items():
        node.set(name, value)
    return node


def text_run(paragraph, value, size, bold=False, color=BLUE):
    run = paragraph.add_run()
    run.text = value
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run._r.get_or_add_rPr().append(element("a:ea", typeface=FONT))


def set_body(shape, paragraphs):
    frame = shape.text_frame
    frame.clear()
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    for index, (lead, detail) in enumerate(paragraphs):
        paragraph = frame.paragraphs[0] if not index else frame.add_paragraph()
        properties = paragraph._p.get_or_add_pPr()
        properties.set("marL", "266700")
        properties.set("indent", "-266700")
        bullet_color = element("a:buClr")
        bullet_color.append(element("a:srgbClr", val="A6A6A6"))
        properties.append(bullet_color)
        properties.append(element("a:buSzPct", val="95000"))
        properties.append(element("a:buFont", typeface="Arial"))
        properties.append(element("a:buChar", char="■"))
        text_run(paragraph, lead, 16, True)
        text_run(paragraph, detail, 16)


def set_footer(shape, source):
    paragraph = shape.text_frame.paragraphs[0]
    paragraph.clear()
    paragraph.alignment = PP_ALIGN.CENTER
    text_run(paragraph, "资料来源：" + source + "申万宏源研究", 10.5, color=RGBColor(0, 0, 0))


def clone_page(presentation, template):
    slide = presentation.slides.add_slide(template.slide_layout)
    for shape in list(slide.shapes):
        slide.shapes._spTree.remove(shape._element)
    for shape in template.shapes:
        slide.shapes._spTree.insert_element_before(deepcopy(shape._element), "p:extLst")
    return slide


def table(slide, headings, rows):
    grid = slide.shapes.add_table(
        len(rows) + 1, len(headings), Inches(.79), Inches(2.85), Inches(11.94), Inches(3.9)
    ).table
    for column, width in zip(grid.columns, [2.25, 4.6, 5.09]):
        column.width = Inches(width)
    for index, row in enumerate([headings, *rows]):
        grid.rows[index].height = Inches(.56 if index == 0 else .72)
        for column, value in enumerate(row):
            cell = grid.cell(index, column)
            cell.fill.solid()
            cell.fill.fore_color.rgb = BLUE if index == 0 else RGBColor.from_string(
                "EAF2F8" if index % 2 else "F6F9FC"
            )
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            paragraph = cell.text_frame.paragraphs[0]
            text_run(paragraph, value, 14, index == 0 or column == 0,
                     RGBColor(255, 255, 255) if index == 0 else BLUE)


def set_plot_layout(chart, left, top, width, height):
    manual = element("c:manualLayout")
    for tag, val in (
        ("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"),
        ("wMode", "factor"), ("hMode", "factor"), ("x", str(left)),
        ("y", str(top)), ("w", str(width)), ("h", str(height)),
    ):
        manual.append(element(f"c:{tag}", val=val))
    layout = element("c:layout")
    layout.append(manual)
    chart._chartSpace.chart.plotArea.insert(0, layout)


def chart_font(font, size):
    font.name = LATIN_FONT
    font.size = Pt(size)
    font.color.rgb = CHART_BLUE
    properties = font._element
    east_asian = properties.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
    if east_asian is None:
        east_asian = element("a:ea")
        properties.append(east_asian)
    east_asian.set("typeface", CHINESE_FONT)


def chart_text(slide, name, center, y, width, text, size, bold=False):
    shape = slide.shapes.add_textbox(
        Inches(center - width / 2), Inches(y), Inches(width), Inches(.24)
    )
    shape.name = name
    frame = shape.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = 0
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    text_run(paragraph, text, size, bold, CHART_BLUE)
    chart_font(paragraph.runs[-1].font, size)


def native_chart(slide, spec, compact, right=False):
    data = CategoryChartData()
    data.categories = spec["tick_labels"] if spec.get("tick_suffix") else spec["labels"]
    for series in spec["series"]:
        data.add_series(series["name"], series["values"])
    chart_type = spec.get("type")
    is_waterfall = chart_type == "waterfall"
    is_stacked = is_waterfall or chart_type in {"stacked", "bridge"}
    is_column = chart_type in {"bar", "column"} or is_stacked
    if is_stacked:
        kind = XL_CHART_TYPE.COLUMN_STACKED
    else:
        kind = XL_CHART_TYPE.COLUMN_CLUSTERED if is_column else XL_CHART_TYPE.LINE
    x = 6.83 if right else .79
    width = 5.85 if compact else 11.94
    chart_shape = slide.shapes.add_chart(
        kind, Inches(x), Inches(2.78), Inches(width), Inches(4.18), data
    )
    chart_shape.name = spec["id"]
    chart = chart_shape.chart
    chart.has_title = True
    title = spec["title"].replace("电费转付率与机房现金回报", "电费转付与机房回报")
    unit = spec["display_unit"]
    title_line = chart.chart_title.text_frame.paragraphs[0]
    title_line.alignment = PP_ALIGN.CENTER
    text_run(title_line, title, 15, color=CHART_BLUE)
    chart_font(title_line.runs[-1].font, 15)
    chart.has_legend = len(spec["series"]) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.TOP
        chart_font(chart.legend.font, 13 if compact else 15)
        chart.legend.include_in_layout = False
        if is_waterfall:
            for index, series_spec in enumerate(spec["series"]):
                if series_spec.get("hidden"):
                    entry = element("c:legendEntry")
                    entry.append(element("c:idx", val=str(index)))
                    entry.append(element("c:delete", val="1"))
                    chart.legend._element.insert_element_before(
                        entry, "c:layout", "c:overlay", "c:spPr", "c:txPr", "c:extLst"
                    )
    for axis in [chart.category_axis, chart.value_axis]:
        axis.major_tick_mark = XL_TICK_MARK.OUTSIDE
        chart_font(axis.tick_labels.font, 14 if compact else 16)
        axis.format.line.color.rgb = AXIS_BLUE
        axis.format.line.width = Pt(.75)
        axis.has_major_gridlines = False
        axis.has_minor_gridlines = False
        text_properties = axis._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}txPr")
        text_properties[0].set("rot", "0")
    chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    tick_interval = spec.get("tick_step", spec.get("x_tick_interval", 1))
    plot_left = .15 if compact else .10
    plot_top = .35 if spec["id"] == "P05" else (.29 if compact else .25)
    plot_width = .82 if compact else .88
    plot_height = .91 - plot_top
    set_plot_layout(chart, plot_left, plot_top, plot_width, plot_height)
    unit_center = x + width * plot_left - (.25 if compact else .22)
    chart_text(slide, f"{spec['id']} 单位", unit_center,
               2.78 + 4.18 * plot_top - .29, 1.1, unit, 11 if compact else 13)
    if tick_interval > 1 or (spec.get("tick_labels") and not spec.get("tick_suffix")):
        chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.NONE
        last = len(spec["labels"]) - 1
        ticks = sorted(set(range(0, last + 1, tick_interval)) | {last})
        for tick in ticks:
            center = x + width * (plot_left + plot_width * (tick + .5) / (last + 1))
            chart_text(slide, f"{spec['id']} 横轴 {tick}", center, 6.64, 1.12 if spec.get("tick_labels") else .6,
                       str(spec.get("tick_labels", spec["labels"])[tick]), 12)
    values = [value for group in spec["series"] for value in group["values"] if value is not None]
    if is_stacked:
        values.extend(
            sum(value for value in column if value is not None)
            for column in zip(*(series["values"] for series in spec["series"]), strict=True)
        )
    if is_column:
        values.append(0)
    low, high = min(values), max(values)
    target = ((high - low) or abs(high) * .2 or 1) / 5
    power = 10 ** math.floor(math.log10(target))
    step = next(factor * power for factor in (1, 2, 2.5, 5, 10) if factor * power >= target)
    chart.value_axis.minimum_scale = math.floor(low / step) * step
    chart.value_axis.maximum_scale = math.ceil(high / step) * step
    chart.value_axis.major_unit = step
    decimals = next(d for d in range(8) if math.isclose(step, round(step, d), abs_tol=1e-12))
    chart.value_axis.tick_labels.number_format = "0" + ("." + "0" * decimals if decimals else "")
    if not is_column:
        chart.value_axis.crosses = XL_AXIS_CROSSES.MINIMUM
        minimum = chart.value_axis.minimum_scale
        maximum = chart.value_axis.maximum_scale
        if minimum < 0 < maximum:
            zero_y = 2.78 + 4.18 * (plot_top + plot_height * maximum / (maximum - minimum))
            zero = slide.shapes.add_connector(
                MSO_CONNECTOR.STRAIGHT, Inches(x + width * plot_left), Inches(zero_y),
                Inches(x + width * (plot_left + plot_width)), Inches(zero_y),
            )
            zero.name = f"{spec['id']} 零线"
            zero.line.color.rgb = RGBColor.from_string(GREY.lstrip("#"))
            zero.line.width = Pt(.6)
    for index, series in enumerate(chart.series):
        series_spec = spec["series"][index]
        rgb = RGBColor.from_string(series_spec["color"].lstrip("#"))
        if is_column:
            if series_spec.get("hidden"):
                series.format.fill.background()
                series.format.line.fill.background()
                continue
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = rgb
            series.format.line.fill.background()
        else:
            series.format.line.color.rgb = rgb
            series.format.line.width = Pt(1.5)
            if series_spec.get("dash"):
                series.format.line.dash_style = MSO_LINE_DASH_STYLE.DASH
            marker = series_spec.get("marker")
            series.marker.style = MARKERS.get(marker, XL_MARKER_STYLE.NONE)
            if marker:
                series.marker.size = 4
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb = rgb
                series.marker.format.line.color.rgb = rgb

    if is_waterfall:
        y_low = chart.value_axis.minimum_scale
        y_high = chart.value_axis.maximum_scale
        annotations = spec.get("annotations", [])
        column_step = width * plot_width / len(spec["labels"])
        for annotation in annotations:
            index = annotation["index"]
            level = (annotation["value"] - y_low) / (y_high - y_low)
            line_y = 2.78 + 4.18 * (plot_top + plot_height * (1 - level))
            center = x + width * plot_left + column_step * (index + .5)
            if index < len(annotations) - 1:
                connector = slide.shapes.add_connector(
                    MSO_CONNECTOR.STRAIGHT, Inches(center + column_step * .20), Inches(line_y),
                    Inches(center + column_step * .80), Inches(line_y)
                )
                connector.name = f"{spec['id']} 成本桥连接 {index}"
                connector.line.color.rgb = RGBColor.from_string(GREY.lstrip("#"))
                connector.line.width = Pt(.65)
            chart_text(slide, f"{spec['id']} 金额 {index}", center, line_y - .28, 1.15,
                       annotation["text"], 14, True)


def build(template_path, model_path, output):
    model = json.loads(model_path.read_text())
    charts = {chart["id"]: chart for chart in styled_charts(model)}
    tables = {sheet["name"]: sheet["rows"] for sheet in model["sheets"]}

    def value(sheet, row, column=1):
        raw = tables[sheet][row - 1][column]
        return raw["value"] if isinstance(raw, dict) else raw

    original_electricity = value("Bridge", 6) * 100
    new_electricity = value("Bridge", 7) * 100
    original_ci = value("Inputs", 6) * 100
    added_ci = value("Inputs", 7) * 100
    annual_res = abs(value("Bridge", 20)) * 100
    annual_ci = abs(value("Bridge", 21)) * 100
    bill = abs(value("Bridge", 22))
    res_count = value("Inputs", 20) / 10000
    resident_weight = value("Inputs", 19) * 100
    pass_through = value("Inputs", 23) * 100
    baseline_yield = value("Bridge", 17)
    adjusted_yield = value("Bridge", 18)
    yield_penalty = value("Bridge", 19)
    baseline_capital = value("Bridge", 15) / 100
    it_mw = value("Inputs", 2)
    grid_mw = value("Bridge", 2)
    high_load = str(charts["P04"]["labels"][-1]).removesuffix("%") + "%"
    low_load = str(charts["P04"]["labels"][0]).removesuffix("%") + "%"
    power_after = charts["P04"]["series"][1]["values"]
    pass_after = charts["P06"]["series"][1]["values"]
    gpu_pct = f"{value('Inputs', 27):.0%}"
    gpu_series = charts["P07"]["series"]
    gpu_labels = [str(label).removesuffix("%") + "%" for label in charts["P07"]["labels"]]
    gpu_index = gpu_labels.index(gpu_pct) if gpu_pct in gpu_labels else None
    price_cut = value("Inputs", 34) if len(tables["Inputs"]) >= 34 else .1
    if gpu_index is not None:
        gpu_text = (f"自持GPU情景下，{gpu_pct}出租率时原年度现金回报为"
                    f"{gpu_series[0]['values'][gpu_index]:.2f}%，分摊后为"
                    f"{gpu_series[1]['values'][gpu_index]:.2f}%。若租价再回落{price_cut:.0%}，回报降至"
                    f"{gpu_series[2]['values'][gpu_index]:.2f}%。")
    else:
        gpu_text = "自持GPU项目的收入随出租率和租价变化，固定需量费用受低用量影响较小。租价下降会进一步压低现金回报。"
    quarterly = tables["Quarter"]
    quarterly_headings = quarterly[0]
    service_column = quarterly_headings.index("通电" if "通电" in quarterly_headings else "园区投运")
    service_quarters = {
        row[0]: row[1]
        for row_number, row in enumerate(quarterly[1:], 2)
        if value("Quarter", row_number, service_column)
    }
    service_base, service_share, service_speed, service_joint = [
        service_quarters.get(scenario, "超出测算期") for scenario in ("基准", "仅分摊", "仅提速", "联合")
    ]
    annual_columns = tables["Annual"][0]
    annual_scope = "园区" if "基准园区现金" in annual_columns else ""
    annual_label = annual_scope or "机房"
    base_cash, share_cash, joint_cash = [
        round(value("Annual", 4, annual_columns.index(f"{scenario}{annual_scope}现金")) * 100)
        for scenario in ("基准", "仅分摊", "联合")
    ]
    presentation = Presentation(template_path)
    properties = presentation.core_properties
    properties.title = "美国数据中心电力成本分摊研究 R4 待审稿"
    properties.author = ""
    properties.last_modified_by = ""
    properties.revision = 1
    template = presentation.slides[2]
    slides = [
        ("联邦新法从输电和零售两层限制成本转嫁", [
            ("输电定价分阶段实施。", "2026年12月3日签署的BAAJA（公法119-155）要求FERC在90天内修订政策并提出规则，拟议发布后一年内发最终规则。既有合格客户也可能调价。"),
            ("零售保护从接入日判断。", "新接入项目的可避免增量成本由计算负荷客户承担，签署前获州批准的安排继续有效。技术修法S.5848已过参院，仍待众院审议。"),
        ], "白宫、美国国会、", []),
        ("项目净新增支出取决于既有费率回收", [
            ("先扣除原电费和接网出资。", f"{it_mw:g}MW IT代表项目按原制度测算电费{original_electricity:.0f}万美元/年，既有接网出资情景为{original_ci:.0f}万美元。条件情景新增电费{new_electricity:.0f}万美元/年，另增接网出资{added_ci:.0f}万美元。"),
            ("居民和其他工商共同受益。", f"若新增收费全额抵扣原转嫁，居民按{resident_weight:.0f}%分摊，居民与其他工商分别少承担{annual_res:.0f}万和{annual_ci:.0f}万美元/年，{res_count:g}万户样本月均少付{bill:.2f}美元。"),
        ], "AEP Ohio、Digital Realty、", ["P03"]),
        ("电量爬坡越慢则单位电费越高", [
            ("固定收费随计费需量走。", f"{it_mw:g}MW IT对应{grid_mw:g}MW接电。电量负荷率从{high_load}降至{low_load}时，分摊后的单位电费从{power_after[-1]:.0f}升至{power_after[0]:.0f}美元/MWh，固定费用由更少电量承摊。"),
            ("既有费率已覆盖部分输电。", "按AEP Ohio费率，125MW合同、月峰100MW时，85%保底下的基本输电费和固定客户费约908万美元/年。担保资金另计。"),
        ], "AEP Ohio、Digital Realty、", ["P04", "P10"] if "P10" in charts else ["P04"]),
        ("能否转付电费决定运营商回报降幅", [
            ("年度现金回报取决于合同。", f"以{baseline_capital:g}亿美元投入的机房为例，税前无杠杆年度现金回报原为{baseline_yield:.2f}%，转付{pass_through:g}%增量电费后降至{adjusted_yield:.2f}%，下降{yield_penalty:.2f}个百分点。"),
            ("电费转付改变最终承担方。", f"不能转付时回报约{pass_after[0]:.2f}%，完全转付时约{pass_after[-1]:.2f}%。全额转付后仍有工程出资与保函费。Colliers首年稳定NOI／成本为7%-10%，和公司披露口径分列。"),
        ], "DLR、Equinix、Colliers、", ["P05", "P06"] if "P05" in charts else ["P06"]),
        ("低利用率放大自持算力项目的现金压力", [
            ("租价与利用率共同决定现金回报。", gpu_text),
            ("长约可稳定硬件收益。", "IREN微软项目按预计年项目EBITDA与硬件投入折算约28.4%，计入机房投资后约18.3%-19.2%。预留硬件更新资金后约5.4%-5.7%，属于项目测算。"),
        ], "IREN、Digital Realty、", ["P07"]),
        ("供电提速可提前形成现金流", [
            ("四种情景沿用同一项目基准。", f"基准、仅分摊、仅提速及联合情景的接电季度分别为{service_base}、{service_share}、{service_speed}、{service_joint}。提速与融资延后均为条件假设。"),
            ("交付提速可抵消部分现金压力。", f"2029年联合情景{annual_label}经营现金为{joint_cash}万美元，基准为{base_cash}万美元，仅分摊为{share_cash}万美元。以上为同一代表项目情景。"),
        ], "AEP Ohio、Digital Realty、", ["P08", "P09"]),
        ("开工与投资先受信用和交付条件影响", [
            ("项目取消压力集中于弱信用边际项目。", "已采购设备与土建付款的调整空间不同。可转付电费且交付提速的项目仍可推进，租金回落时低利用率项目更易延后。"),
            ("电网投资和算力扩张需分别跟踪。", "新增负荷仍需发输配电设施。监测费率申报、州级安排、担保生效和实际接电日期，可及早识别2027-2029年支出节奏变化。"),
        ], "美国国会、", []),
    ]
    if "P02" in charts:
        slides.insert(1, ("历史成本转嫁有据可查但政策增量仍取决于实施", [
            ("历史研究揭示既有成本缺口。", "四电网研究估计2025年数据中心驱动输电工程成本82.50亿美元，其承担全部入样工程31.16亿美元。资本与年度账单口径需分开。"),
            ("草案反事实样本错配。", "Grid Strategies把非得州未来40.3GW与全美既有192TWh比较。十年350亿美元是旧草案作者估计，签署版净额仍待核算。"),
        ], "Cornell、Grid Strategies、", ["P02"]))
    for index, (title, body, source, ids) in enumerate(slides, 1):
        slide = clone_page(presentation, template)
        number, heading, content, footer = slide.shapes
        number._element.xpath(".//a:t")[0].text = str(index)
        heading.text = title
        set_body(content, body)
        set_footer(footer, source)
        for chart_index, chart_id in enumerate(ids):
            native_chart(slide, charts[chart_id], len(ids) == 2, chart_index == 1)
        if index == 1:
            table(slide, ["适用环节", "义务或时间", "项目影响"], [
                ["§2107(a) 输电", "嵌入成本加合理评估的新增输电成本", "新增成本已支付部分抵扣年度收入需求"],
                ["FERC规则", "最迟2027年3月3日拟议规则", "截至研究日未见专属案号。最终规则后另看费率申报"],
                ["§229 零售", "成法日及以后接入的场址", "不转嫁合理增量成本，抵扣既有出资或担保"],
                ["既有安排", "成法前已获州批准的安排继续有效", "已投运及扩建项目应逐项判断"],
                ["ERCOT与技术修法", "ERCOT选址例外有明确的条款范围", "输电适用待解释。零售另核，通信设施排除待审"],
            ])
        if index == len(slides):
            table(slide, ["承担主体", "近期影响", "影响2027-2029年投资的条件"], [
                ["大云厂商", "接网资本与担保需求上升", "已承诺项目受影响相对小。接电速度决定设备利用"],
                ["新云算力", "保证金和固定费用挤占现金", "融资额度、租金与用量决定开工和设备投放"],
                ["机房开发商", "租约决定新增电费如何转付", "需求承诺不足时延迟开工。业主与客户分别测算"],
                ["公用事业", "担保降低烂尾引致搁浅资产风险", "若接网提速且负荷兑现，电力基建支出可能提前"],
                ["算力与Token", "利用率及竞争影响成本传导", "分别跟踪机房租赁和算力服务价格"],
            ])
    for _ in range(4):
        reference = presentation.slides._sldIdLst[0]
        presentation.part.drop_rel(reference.rId)
        presentation.slides._sldIdLst.remove(reference)
    presentation.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.template, args.model, args.output)
