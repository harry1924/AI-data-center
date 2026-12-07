"""Build the editable presentation chart workbook from the reviewed CSV snapshot."""
import csv
import sys
from zipfile import ZipFile

from lxml import etree
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import chart_delivery as charts
from temporal_charts import IDS as TEMPORAL, create as temporal_chart
from roadshow_data import add_reader_sheets

DATA = ROOT / "data"
VERSION = "R9 dbed7567"
BEA = "https://www.bea.gov/data/gdp/gross-domestic-product"
FED = "https://www.federalreserve.gov/releases/z1/"
CENSUS = "https://www.census.gov/construction/c30/current/index.html"
WEALTH = "https://www.aeaweb.org/articles?id=10.1257/aer.20200208"
PAGES = [
    ("G03b", "G03"), ("G01", "G02"), ("G09a", "G09d"), ("G07a", "G07b"),
    ("G13a", "G13b"), ("G13e", "P06R_US_GDP"), ("G13c", "G13d"),
    ("G07c", "P08R_ANNUAL_CHANGE"), ("G15a", "G15b"), ("G08b", "G09c"),
    ("G10a", "G10b"), ("G08e", "P12R_CUMULATIVE_LOSS"),
]
CSV = {
    "G03b":"annual_ai_bridge.csv", "G03":"quarterly_ai_bridge.csv",
    "G01":"quarterly.csv", "G02":"quarterly.csv;expenditure.csv",
    "G09a":"ai_investment_mechanism_quarterly.csv", "G09d":"ai_investment_shock_mechanism_quarterly.csv",
    "G07a":"quarterly_ai_bridge.csv", "G07b":"quarterly_ai_bridge.csv",
    "G13a":"wealth_history_comparison.csv", "G13b":"wealth_history_comparison.csv",
    "G13e":"wealth_response_us_listed_annual.csv", "P06R_US_GDP":"wealth_response_us_listed_annual.csv",
    "G13c":"wealth_response_annual.csv", "G13d":"wealth_response_annual.csv",
    "G07c":"quarterly_ai_bridge.csv", "P08R_ANNUAL_CHANGE":"annual_ai_bridge.csv",
    "G15a":"capex_sensitivity_chart_annual.csv", "G15b":"capex_sensitivity_chart_quarterly.csv",
    "G08b":"ai_shock_quarterly.csv", "G09c":"ai_wealth_mechanism_quarterly.csv",
    "G10a":"ai_stress_annual.csv", "G10b":"ai_stress_annual.csv",
    "G08e":"ai_shock_quarterly.csv", "P12R_CUMULATIVE_LOSS":"ai_shock_quarterly.csv",
}
FILTERS = {
    "G13a":"scope=ai_basket", "G13b":"scope=all_listed",
    "G13e":"scope=us_listed; year=2027/2028; shock_wealth_change_nominal_bn/1000",
    "P06R_US_GDP":"scope=us_listed; year=2027/2028; Y=gdp_growth_change_pp",
    "G13c":"scope=ai_basket; year=2027/2028", "G13d":"scope=all_listed; year=2027/2028",
    "P08R_ANNUAL_CHANGE":"scenario=base; 2024-2029",
    "P12R_CUMULATIVE_LOSS":"scenario=I/W/IW; Y=-cumulative_real_output_diff_bn",
    "G10a":"year=2028; all investment_case and stock_drop_pct",
    "G10b":"year=2029; all investment_case and stock_drop_pct",
    "G08b":"scenario=B/I/W/IW; Y=gdp_growth_diff_pp",
    "G08e":"scenario=I/W/IW; Y=gdp_level_diff_pct",
}


def panel_set():
    tables, _, _ = charts.load_inputs(DATA)
    pairs = {panel.id:(panel, rows, spec) for panel, rows, spec in
             charts.make_panels(tables, charts.pressure_path_note(DATA))}
    basis = pairs["G13c"][0]
    response = replace(basis, id="P06R_US_GDP", title="美股涨跌与全年GDP增速变化",
                       note="仅美国上市股票。2027Q1相对基准季末价的额外涨跌。", table="美股GDP响应")
    by_shock = {}
    for row in charts.read_csv(DATA / CSV[response.id]):
        if row["scope"] == "us_listed" and row["year"] in ("2027", "2028"):
            shock = row["price_shock_pct"]
            by_shock.setdefault(shock, {"price_shock_pct":shock, "status":"conditional"})[
                f"diff_{row['year']}"] = row["gdp_growth_change_pp"]
    tables[response.table] = [by_shock[str(shock)] for shock in range(-30, 31, 5)]
    annual = charts.Panel("P08R_ANNUAL_CHANGE", "年度", "AI与非AI对GDP增速变化的贡献",
                          charts.UA, "年度增速变化", "year", (
        charts.Curve("AI贡献变化", charts.AI_CAPEX, "yoy_change_ai_total_pp", "column"),
        charts.Curve("非AI贡献变化", charts.NON_AI, "yoy_change_non_ai_pp", "column"),
        charts.Curve("GDP增速变化", charts.BLUE, "yoy_change_gdp_calendar_pct", "line"),
    ), "同比较上年全年增速，单位百分点。各项有符号贡献合计等于GDP增速变化。", mode="stack")
    tables[annual.table] = [row for row in charts.read_csv(DATA / CSV[annual.id])
                           if row["scenario"] == "base" and "2024" <= row["year"] <= "2029"]
    cumulative = charts.Panel("P12R_CUMULATIVE_LOSS", "产出", "投资与财富冲击的累计产出损失",
                              "十亿美元（2017价）", "累计产出损失", "quarter", (
        charts.Curve("I 投资", charts.AI_CAPEX, "I", "line"),
        charts.Curve("W 财富", charts.AI_WEALTH, "W", "line"),
        charts.Curve("IW 联合", charts.DARK, "IW", "line"),
    ), "相对B，正值为损失。源字段已逐季折算并累加，仅反号。")
    by_quarter = {}
    for row in charts.read_csv(DATA / CSV[cumulative.id]):
        case, quarter = row["scenario"], row["quarter"]
        if case in ("I", "W", "IW"):
            by_quarter.setdefault(quarter, {"quarter":quarter, "status":row["status"]})[case] = str(
                -float(row["cumulative_real_output_diff_bn"]))
    tables[cumulative.table] = [by_quarter[quarter] for quarter in sorted(by_quarter)]
    for panel in (response, annual, cumulative):
        rows = tables[panel.table]
        pairs[panel.id] = (panel, list(enumerate(rows, 2)), charts.build_panel(panel,rows))
    pairs[response.id][2]["numeric_domain"] = [-30,30,10,"美股额外涨跌（%）"]
    for cid in ("G08e",):
        panel, rows, spec = pairs[cid]
        pairs[cid] = (replace(panel, curves=panel.curves[1:]), rows,
                      {**spec, "series":spec["series"][1:]})
    pairs[annual.id][2]["saturated_columns"] = True
    pairs[cumulative.id][2]["title"] = "累计损失（2017价，十亿美元）"
    return pairs, tables


C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def polish_charts(path, selected):
    target = path.with_suffix(".partial")
    with ZipFile(path) as source, ZipFile(target,"w") as result:
        patches = {f"xl/charts/chart{i+1}.xml":spec
                   for i, (_,_,spec) in enumerate(selected)
                   if spec["id"] in {"P06R_US_GDP","G13c","G13d"}}
        g01_index = next(i+1 for i,(panel,_,_) in enumerate(selected) if panel.id=="G01")
        capex_index = next(i+1 for i,(panel,_,_) in enumerate(selected) if panel.id=="G15a")
        capex_spec = selected[capex_index-1][2]
        levels = list(map(float,capex_spec["labels"]))
        chosen = next(i for i,x in enumerate(levels) if abs(x - (max(levels)-10)) < 1e-8)
        for item in source.infolist():
            contents = source.read(item)
            if item.filename == f"xl/charts/chart{g01_index}.xml":
                chart = etree.fromstring(contents)
                for series in chart.findall(".//"+C+"lineChart/"+C+"ser"):
                    if series.find(C+"errBars") is not None:
                        series.getparent().remove(series)
                body = chart.find(C+"chart")
                if body.find(C+"dispBlanksAs") is None:
                    body.find(C+"plotVisOnly").addnext(etree.Element(C+"dispBlanksAs",val="gap"))
                contents = etree.tostring(chart,encoding="utf-8",xml_declaration=True,standalone=True)
            if item.filename == f"xl/charts/chart{capex_index}.xml":
                # Label the same two data points as the published slide. Use
                # the series value so Excel updates the labels after an edit.
                chart = etree.fromstring(contents)
                groups = chart.findall(".//"+C+"scatterChart/"+C+"ser/"+C+"dLbls")
                for group in groups:
                    for label in group.findall(C+"dLbl"):
                        idx = int(label.find(C+"idx").get("val"))
                        for child in list(label)[1:]:
                            label.remove(child)
                        if idx == chosen:
                            etree.SubElement(label,C+"numFmt",formatCode='0.000"%"',sourceLinked="0")
                            etree.SubElement(label,C+"dLblPos",val="t")
                            etree.SubElement(label,C+"showVal",val="1")
                        else:
                            etree.SubElement(label,C+"delete",val="1")
                contents = etree.tostring(chart,encoding="utf-8",xml_declaration=True,standalone=True)
            if item.filename in patches:
                spec = patches[item.filename]
                chart = etree.fromstring(contents)
                axis = chart.find(".//"+C+"valAx")
                title = axis.find(C+"title")
                if title is not None:
                    axis.remove(title)
                axis.find(C+"numFmt").set("formatCode",'0"%"')
                for i, series in enumerate(chart.findall(".//"+C+"scatterChart/"+C+"ser")):
                    if spec["id"] in {"G13c","G13d"}:
                        for title_value in series.xpath("./*[local-name()='tx']//*[local-name()='v']"):
                            title_value.text = f"{2027+i}年"
                contents = etree.tostring(chart,encoding="utf-8",xml_declaration=True,standalone=True)
            result.writestr(item,contents)
    target.replace(path)


def main():
    pairs, tables = panel_set()
    selected = [pairs[cid] for pair in PAGES for cid in pair]
    assert len(selected) == 24
    path = HERE / "AI投资与美国GDP_PPT图表底稿.xlsx"
    # Only this workbook uses a shared wealth-response scale for direct scope comparison.
    scale = charts.native_scale
    charts.native_scale = lambda spec: (-.4,.4,.2,1) if spec["id"] in {"G13c","G13d"} else scale(spec)
    with xlsxwriter.Workbook(path, {"strings_to_urls":False,"strings_to_formulas":False}) as book:
        book.set_properties({"created":datetime(2026,12,6)})
        add_reader_sheets(book, PAGES, pairs, CSV)
        fmt = charts.styles(book)
        selected_tables = {panel.table:tables[panel.table] for panel, _, _ in selected}
        cols = charts.data_sheets(book, selected_tables, fmt, VERSION)
        for pair in selected:
            if pair[0].id in TEMPORAL:
                temporal_chart(book,pair,cols,fmt,VERSION)
            else:
                charts.native_charts(book,[pair],cols,fmt,VERSION)
        charts.sources_sheet(book, selected, fmt, VERSION, [{"file":name} for name in dict.fromkeys(CSV.values())])
    polish_charts(path, selected)
    with (HERE / "slide_chart_map.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["slide","position","chart_id","reuse_or_new","source_csv","fields","filter",
                         "range","unit","worksheet","embedded_data","source_urls"])
        for page, ids in enumerate(PAGES, 2):
            for side, cid in zip(("left","right"),ids):
                panel, _, spec = pairs[cid]
                wealth = cid.startswith(("G13","P06","G09c"))
                urls = [BEA, FED, WEALTH] if wealth else [BEA, CENSUS]
                fields = [panel.period, *(c.key for c in panel.curves),*(panel.band[:2] if panel.band else ())]
                writer.writerow([page,side,cid,"新增" if cid.startswith("P") else "复用",
                    CSV[cid],";".join(fields),FILTERS.get(cid,"沿用R9图表口径"),
                    f"{spec['labels'][0]} 至 {spec['labels'][-1]}",
                    " / ".join(filter(None,[panel.unit,panel.secondary_unit])),cid,f"ppt/charts/chart{(page-2)*2+(1 if side=='left' else 2)}.xml → 嵌入表 {cid}",";".join(urls)])
    with (HERE / "sources.md").open("w", encoding="utf-8") as stream:
        stream.write("# 路演图表来源\n\n计算版本 GDP-20261206-r4。采用 R9 已复审输出，未重跑模型。")
        stream.write("预测依赖研究模型的条件输入。原始公开来源与模型输出的关系见项目 [README](../README.md) 与 [模型](../MODEL.md)。\n\n")
        stream.write("| 图号 | 最终 CSV | 原始公开证据入口 |\n|---|---|---|\n")
        for cid, names in CSV.items():
            files = " · ".join(f"[{name}](../data/{name})" for name in names.split(";"))
            if cid.startswith(("G13","P06","G09c")):
                evidence = f"[BEA]({BEA}) · [美联储 Z.1]({FED}) · [股票财富消费文献]({WEALTH})"
            else:
                evidence = f"[BEA]({BEA}) · [美国人口普查局建设支出]({CENSUS})"
            stream.write(f"| {cid} | {files} | {evidence} |\n")
        stream.write("\n[逐图字段、单位和情景筛选](slide_chart_map.csv)。上表链接用于追溯输入及参数，图中的估计、归因和情景数值来自各最终 CSV。\n")
    text = (HERE/"PPT_EXECUTION_BRIEF.md").read_text()
    body = text.split("### 封面",1)[1].split("## 五、交付文件",1)[0]
    (HERE/"AI投资与美国GDP_PPT文字与配图.md").write_text(
        "# AI投资与美国GDP · 文字与配图稿\n\n逐页数据字段、筛选和工作表见 [图表映射](slide_chart_map.csv)。\n\n### 封面"+body.rstrip()+"\n")


if __name__ == "__main__":
    main()
