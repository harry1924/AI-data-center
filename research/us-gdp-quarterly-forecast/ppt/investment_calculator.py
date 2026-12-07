"""Editable annual GDP sensitivity based on the published no-equity-shock grid."""
from collections import defaultdict

import chart_delivery as charts

SHEET = "投资增速测算"
YEARS = (2027, 2028, 2029)


def write_calculator(book, records, source_url, fmt):
    cases = defaultdict(dict)
    for row in records:
        if float(row["stock_drop_pct"]) == 0:
            cases[row["investment_case"]][int(row["year"])] = row
    scenarios = sorted(cases.values(), key=lambda case: float(case[2027]["ai_investment_growth_2027_pct"]))
    base, selected = cases["base"], cases["50"]
    assert len(scenarios) == 6 and scenarios[-1] is base
    start = float(base[2026]["gdp_level_bn"])
    assert all(float(case[2026]["gdp_level_bn"]) == start for case in scenarios)

    ws = charts.sheet(book, SHEET)
    ws.set_tab_color("#00AAEB")
    for col, width in enumerate([20, 22, 22, 23, 24, 24]):
        ws.set_column(col, col, width)
    ws.set_selection("B4")
    ws.set_landscape()
    ws.fit_to_pages(1, 1)
    ws.print_area("A1:F29")

    def style(pattern, **props):
        return book.add_format({"num_format": pattern, "font_name": "Microsoft YaHei",
                                "font_color": "#003296", "valign": "vcenter", **props})

    percent = style("0.0000%")
    grid_x = style("0.000000%")
    amount = style("#,##0.00")
    delta = style("+0.0000;-0.0000;0.0000", bold=True)
    editable = style("0.00####%", bold=True, font_size=16, bg_color="#D1F2FF", border=2,
                     border_color="#003296", align="center")
    ws.merge_range("A1:F1", "美国 AI 投资增速对全年实际 GDP 的影响", fmt["title"])
    ws.set_row(0, 34)
    ws.merge_range("A2:F2", "修改蓝框中的百分比，查看 2027 至 2029 年美国全年实际 GDP 增速和水平相对基准的变化。", fmt["note"])
    ws.write_url("A3", "internal:'按页查阅'!A1", fmt["link"], "返回按页查阅")
    ws.write("A4", "2027 年 AI 投资增速", fmt["header"])
    ws.write_number("B4", 0.50, editable)
    ws.merge_range("C4:F4", "例：输入 30%。口径为美国境内实际 AI 固定投资的全年同比增速。", fmt["note"])
    ws.set_row(3, 32)
    ws.data_validation("B4", {"validate": "decimal", "criteria": "between", "minimum": "=$A$17-0.0000000049",
                              "maximum": "=$A$22+0.0000000049", "error_title": "输入值超出范围",
                              "error_message": "请输入 −20% 至 87.287731% 之间的百分比，例如 30%。"})
    ws.write("A5", "测算方式", fmt["header"])
    ws.merge_range("B5:F5", "", fmt["flag"])
    ws.write_formula("B5", '=IF(NOT(ISNUMBER(B4)),"请输入百分比，例如 30%",'
                     'IF(OR($F$24<$A$17,$F$24>$A$22),"超出模型覆盖范围",'
                     'IF(COUNTIF($A$17:$A$22,$F$24)>0,"完整模型已运行档位","相邻档位之间的插值估算")))',
                     fmt["flag"], "完整模型已运行档位")
    ws.set_row(4, 22)
    ws.write_row("A7", ["日历年", "基准 GDP 增速", "输入情景 GDP 增速", "增长差（百分点）",
                        "GDP 水平差（%）", "GDP 水平差（十亿美元）"], fmt["header"])
    ws.set_row(6, 33)
    for i, (year, col) in enumerate(zip(YEARS, "DEF"), 8):
        data = selected[year]
        ws.write_number(f"A{i}", year)
        last_base = "$B$24" if year == 2027 else f"{chr(ord(col)-1)}22"
        ws.write_formula(f"B{i}", f"={col}22/{last_base}-1", percent, float(base[year]["gdp_calendar_pct"])/100)
        last_scenario = "$B$24" if year == 2027 else f"{chr(ord(col)-1)}26"
        def result(cell, expr, form, cache):
            ws.write_formula(f"{cell}{i}", f'=IF(ISNUMBER($B$25),{expr},"")', form, cache)
        result("C", f"{col}26/{last_scenario}-1", percent, float(data["gdp_calendar_pct"])/100)
        result("D", f"(C{i}-B{i})*100", delta, float(data["gdp_growth_diff_pp"]))
        result("E", f"{col}26/{col}22-1", percent, float(data["gdp_level_diff_pct"])/100)
        result("F", f"{col}26-{col}22", amount, float(data["gdp_level_diff_bn"]))
        ws.set_row(i-1, 22)

    notes = ["2027 年各季相对基准的投资缺口逐步形成，达到所填的全年目标。2028 年起实际 AI 投资沿用基准的季度增速，保留 2027Q4 的相对水平缺口。",
             "股价和股票财富路径维持基准。结果已计入相关进口抵消及模型的内生反馈。金额为 2017 年不变价十亿美元。",
             "六个已运行档位直接取模型结果；其间按相邻两档的年度 GDP 水平线性插值，再计算全年增速。PPT 原图保留出稿时的读数。"]
    for r, text in enumerate(notes, 11):
        ws.merge_range(f"A{r}:F{r}", text, fmt["note"])
        ws.set_row(r-1, 24)

    ws.merge_range("A15:F15", "复算底表　｜　六档完整模型结果", fmt["title"])
    ws.set_row(14, 26)
    ws.write_row("A16", ["AI 投资增速", "2027 实际 AI 投资", "股票额外冲击", "2027 实际 GDP",
                         "2028 实际 GDP", "2029 实际 GDP"], fmt["header"])
    for r, case in enumerate(scenarios, 17):
        data = case[2027]
        # The source growth rates are exposed to six decimal places in percentage points.
        ws.write_number(f"A{r}", round(float(data["ai_investment_growth_2027_pct"])/100, 8), grid_x)
        ws.write_number(f"B{r}", float(data["ai_real_2027_bn"]), amount)
        ws.write_number(f"C{r}", 0, percent)
        for col, year in zip("DEF", YEARS):
            ws.write_number(f"{col}{r}", float(case[year]["gdp_level_bn"]), amount)
    ws.write("A24", "2026 实际 GDP", fmt["header"])
    ws.write_number("B24", start, amount)
    ws.write("E24", "输入值（六位小数 %）", fmt["header"])
    ws.write_formula("F24", '=IF(ISNUMBER(B4),ROUND(B4,8),"")', grid_x, 0.50)
    ws.write("A25", "相邻下档序号", fmt["header"])
    ws.write_formula("B25", '=IF(AND(ISNUMBER(F24),F24>=A17,F24<=A22),MIN(MATCH(F24,A17:A22,1),5),"")',
                     None, 4)
    ws.write("C25", "向上档插值权重", fmt["header"])
    ws.write_formula("D25", '=IF(ISNUMBER(B25),(F24-INDEX(A17:A22,B25))/'
                     '(INDEX(A17:A22,B25+1)-INDEX(A17:A22,B25)),"")', percent, 0)
    ws.write("C26", "情景年度实际 GDP", fmt["header"])
    for col, year in zip("DEF", YEARS):
        bounds = f"{col}17:{col}22"
        ws.write_formula(f"{col}26", f'=IF(ISNUMBER($B$25),INDEX({bounds},$B$25)+$D$25*'
                         f'(INDEX({bounds},$B$25+1)-INDEX({bounds},$B$25)),"")',
                         amount, float(selected[year]["gdp_level_bn"]))
    ws.merge_range("A28:F28", "2026 年 GDP 基期含第四季度即时估计。投资和 GDP 为 2017 年不变价十亿美元。投资增速列显示至小数点后六位。", fmt["note"])
    ws.set_row(27, 24)
    ws.write_url("A29", source_url, fmt["link"], "查看原始情景 CSV")
