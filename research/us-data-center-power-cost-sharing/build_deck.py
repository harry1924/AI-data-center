"""Build the editable presentation from the user's template and shared model."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

FONT = "微软雅黑"
BLUE = RGBColor.from_string("003A70")
PALETTE = ["0070C0", "C00000", "21A38C", "7030A0", "E38B12"]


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


def native_chart(slide, spec, compact, right=False):
    data = CategoryChartData()
    data.categories = spec["labels"]
    for series in spec["series"]:
        data.add_series(series["name"], series["values"])
    is_column = spec.get("type") in {"bar", "column"}
    kind = XL_CHART_TYPE.COLUMN_CLUSTERED if is_column else XL_CHART_TYPE.LINE_MARKERS
    chart_shape = slide.shapes.add_chart(
        kind, Inches(6.83 if right else .79), Inches(2.78),
        Inches(5.85 if compact else 11.94), Inches(4.18), data
    )
    chart_shape.name = spec["id"]
    chart = chart_shape.chart
    chart.has_title = True
    text_run(chart.chart_title.text_frame.paragraphs[0],
             spec["title"] + "（" + spec["unit"] + "）", 15, True)
    chart.has_legend = len(spec["series"]) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.font.name = FONT
        chart.legend.font.size = Pt(12)
        chart.legend.include_in_layout = False
    for axis in [chart.category_axis, chart.value_axis]:
        axis.major_tick_mark = XL_TICK_MARK.OUTSIDE
        axis.tick_labels.font.name = FONT
        axis.tick_labels.font.size = Pt(12)
        axis.format.line.color.rgb = RGBColor.from_string("5B9BD5")
    chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    values = [value for group in spec["series"] for value in group["values"] if value is not None]
    if is_column:
        values.append(0)
    low, high = min(values), max(values)
    target = ((high - low) or abs(high) * .2 or 1) / 5
    power = 10 ** math.floor(math.log10(target))
    step = next(factor * power for factor in (1, 2, 2.5, 5, 10) if factor * power >= target)
    chart.value_axis.minimum_scale = math.floor(low / step) * step
    chart.value_axis.maximum_scale = math.ceil(high / step) * step
    chart.value_axis.major_unit = step
    chart.value_axis.tick_labels.number_format = "0.##"
    for series, color in zip(chart.series, PALETTE):
        rgb = RGBColor.from_string(color)
        if is_column:
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = rgb
        else:
            series.format.line.color.rgb = rgb
            series.format.line.width = Pt(2)
            series.marker.size = 5
            series.marker.format.fill.solid()
            series.marker.format.fill.fore_color.rgb = rgb
            series.marker.format.line.color.rgb = rgb


def build(template_path, model_path, output):
    model = json.loads(model_path.read_text())
    charts = {chart["id"]: chart for chart in model["charts"]}
    cash_2029 = [round(series["values"][-1] * 100) for series in charts["P09"]["series"]]
    base_cash, share_cash, _, joint_cash = cash_2029
    presentation = Presentation(template_path)
    properties = presentation.core_properties
    properties.title = "美国数据中心电力成本分摊研究"
    properties.author = ""
    properties.last_modified_by = ""
    properties.revision = 1
    template = presentation.slides[2]
    slides = [
        ("联邦新法从输电和零售两层限制成本转嫁", [
            ("输电定价分阶段实施。", "BAAJA于2026年12月3日签署。FERC须在90天内修订定价政策并提出规则，拟议规则发布后一年内完成最终规则。既有合格客户也可能面临调价。"),
            ("零售保护从接入日判断。", "新接入项目的可避免增量成本由计算负荷客户承担，签署前获州批准的安排继续有效。技术修法S.5848已过参院，仍待众院审议。"),
        ], "白宫、美国国会、", []),
        ("项目净新增支出取决于既有费率回收", [
            ("先扣除原电费和接网出资。", "100MW IT项目原付电费5382万美元/年，已出资接网2000万美元。条件情景新增电费1152万美元/年，另增接网出资2000万美元。"),
            ("居民和其他工商共同受益。", "假设1152万美元全额替代原转嫁，按六四分担，居民和其他工商分别少承担691万和461万美元/年，百万户样本每户每月少付0.58美元。"),
         ], "AEP Ohio、Digital Realty、", ["P03"]),
        ("电量爬坡越慢则单位电费越高", [
            ("固定收费随计费需量走。", "100MW IT负荷对应120MW接电。负荷率从85%降至25%时，分摊后的单位电费从79升到134美元/MWh，最低需量收费分摊到更少的电量。"),
            ("保证金会占用前期现金。", "已缴担保应抵扣，净增的可退还本金按资金占用跟踪。用现金担保和用保函的成本不同，提前退出还可能触发未回收成本。"),
         ], "AEP Ohio、Digital Realty、", ["P04"]),
        ("能否转付电费决定运营商回报降幅", [
            ("年度现金回报取决于合同。", "以12亿美元投入的机房为例，税前无杠杆年度现金回报原为11.70%，电费转付一半后降至11.01%，下降0.69个百分点。"),
            ("电费转付改变最终承担方。", "不能转付时现金回报约10.54%，完全转付时约11.48%。即使电费全额转出，业主仍承担新增接网投入和保函费用。"),
         ], "AEP Ohio、Digital Realty、", ["P06"]),
        ("低利用率放大自持算力项目的现金压力", [
            ("租价与利用率共同决定现金回报。", "自持GPU情景下，80%出租率对应的原回报为6.12%，分摊后为5.54%。若租价再回落10%，回报进一步降至3.14%。"),
            ("企业融资条件决定项目取舍。", "大云厂商更有能力提供信用支持。新云厂商的资金和租金更敏感，机房开发商则受租赁转付和客户承诺约束。"),
         ], "AEP Ohio、Digital Realty、", ["P07"]),
        ("供电提速可提前形成现金流", [
            ("四种情景沿用同一项目基准。", "分别施加成本分摊和审批供电提速，观察建设支出前移与可投运容量增加。提速幅度取自条件假设，实际交付受工程进度约束。"),
            ("开工延后与交付提速可以相互抵消。", f"2029年联合情景的机房经营现金为{joint_cash}万美元，接近基准的{base_cash}万美元，高于仅分摊的{share_cash}万美元。模型按同一代表项目测算。"),
         ], "AEP Ohio、Digital Realty、", ["P08", "P09"]),
        ("开工与投资先受信用和交付条件影响", [
            ("项目取消压力集中于弱信用边际项目。", "已采购设备与土建付款的调整空间不同。可转付电费且交付提速的项目仍可推进，租金回落时低利用率项目更易延后。"),
            ("电网投资和算力扩张需分别跟踪。", "新增负荷仍需发输配电设施。监测费率申报、州级安排、担保生效和实际接电日期，可及早识别2027-2029年支出节奏变化。"),
        ], "美国国会、", []),
    ]
    if "P02" in charts:
        slides.insert(1, ("历史成本转嫁有据可查但政策增量仍取决于实施", [
            ("历史研究揭示既有成本缺口。", "四电网研究估计2025年数据中心驱动工程成本82.50亿美元，图示数据中心分担31.16亿美元。工程造价和年化电费须分别核算。"),
            ("草案估算提供量级参照。", "Grid Strategies估算40.3GW样本十年新增输电收费约350亿美元。样本排除得州，结果取决于原费率、纳入范围及投运时间。"),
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
                ["ERCOT与技术修法", "ERCOT选址例外有明确的条款范围", "分别核查输电与零售。通信设施排除仍属待审修订"],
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
