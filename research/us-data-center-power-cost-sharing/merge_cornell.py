"""Append public Cornell and company disclosure evidence to the project model."""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

model_path, csv_path, output_path = map(Path, sys.argv[1:])
model = json.loads(model_path.read_text(encoding="utf-8"))
source = list(csv.DictReader(csv_path.open(encoding="utf-8")))
grid_by_year = defaultdict(set)
data = defaultdict(lambda: [0.0, 0.0])
detail = [["年", "电网", "群体", "归因成本（百万美元）", "作者图示分摊（百万美元）"]]
for row in source:
    year = int(row["year"])
    attribution = float(row["raw_attribution_usd_m"])
    allocated = float(row["author_sankey_display_allocation_usd_m"])
    detail.append([year, row["grid"], row["class"], attribution, allocated])
    grid_by_year[year].add(row["grid"])
    if row["class"] == "data_center":
        data[year][0] += attribution / 1000
        data[year][1] += allocated / 1000
years = range(2020, 2026)
summary = [["年", "数据中心负荷归因", "数据中心费率承担", "覆盖电网数"]]
for row, year in enumerate(years, 2):
    coverage = len(grid_by_year[year])
    values = [None, None]
    if coverage == 4:
        values = [
            {"formula": f'=SUMIFS(CornellRaw!${col}$2:${col}${len(detail)},CornellRaw!$A$2:$A${len(detail)},A{row},CornellRaw!$C$2:$C${len(detail)},"data_center")/1000',
             "value": data[year][item]}
            for item, col in enumerate("DE")
        ]
    summary.append([year, *values, coverage])
model["sheets"] += [{"name": "CornellRaw", "rows": detail}, {"name": "Cornell", "rows": summary}]
model["charts"].insert(0, {
    "id": "P02", "title": "四电网数据中心负荷归因成本高于费率承担",
    "unit": "十亿美元", "labels": [str(year) if year != 2021 else "2021缺值" for year in years], "type": "bar",
    "x_title": "批准年（2021年缺CAISO）",
    "series": [
        {"name": summary[0][item + 1], "values": [data[year][item] if len(grid_by_year[year]) == 4 else None for year in years],
         "formulas": [f"=Cornell!{col}{row}" for row in range(2, 8)]}
        for item, col in enumerate("BC")
    ],
    "source": "Nature Energy（doi:10.1038/s41560-026-02163-x）；Zenodo 23019736；申万宏源研究",
    "note": "PJM、MISO、CAISO 和 ERCOT。成本对应论文公共基础设施样本和模型归因，分摊沿用作者流向图归一口径。2021年缺CAISO，四区合计留空。两组序列差额是历史归因与分摊的差额。"
})
returns_path = csv_path.with_name("returns_data.json")
returns = json.loads(returns_path.read_text(encoding="utf-8"))
# Match actual disclosure periods across both companies. The full histories remain in the source sheet.
by_company = {name: {r["period"] for r in returns if r["company"] == name}
              for name in {r["company"] for r in returns}}
periods = sorted(set.intersection(*by_company.values()))
groups = list(dict.fromkeys((r["company"], r["category"]) for r in returns))
tickers = {"Digital Realty": "DLR", "Equinix": "EQIX"}
labels = [f"{tickers.get(company, company)} {category}" for company, category in groups]
source_rows = [["披露公司", "季度", "类别", "披露现金收益率（%）", "披露公式或口径", "原始披露链接", "披露定位"]]
record_rows = {}
for record in returns:
    group_key = (record["company"], record["category"])
    period_key = record["period"]
    record_key = (period_key, group_key)
    if record_key in record_rows:
        raise ValueError(f"重复收益率披露 {record_key}")
    record_rows[record_key] = (len(source_rows)+1, record["pct"])
    source_rows.append([record["company"], period_key, record["category"], record["pct"],
                        record["measure"], record["url"], record["location"]])
model["sheets"].append({"name": "ReturnDisclosures", "rows": source_rows})
series = []
for group_key, name in zip(groups, labels):
    values = []
    formulas = []
    for period in periods:
        observation = record_rows.get((period, group_key))
        if observation is None:
            values.append(None)
            formulas.append("=NA()")
        else:
            row, value = observation
            values.append(value)
            formulas.append(f"=ReturnDisclosures!D{row}")
    series.append({"name": name, "values": values, "formulas": formulas})
model["charts"].append({
    "id": "P05",
    "title": "数据中心公司的披露现金收益率",
    "definitions": ["DLR 公司预计稳定NOI／预计总开发投资",
                    "EQIX 同店近四季现金毛利／未折旧PP&E",
                    "Colliers 北美超大规模按需开发稳定期收益参照 7%-10%"],
    "x_tick_interval": 2,
    "unit": "%",
    "labels": [period[2:] for period in periods],
    "type": "line" if all(None not in item["values"] for item in series) else "bar",
    "x_title": "共同披露季度 2024Q1-2026Q3",
    "series": series,
    "source": "Digital Realty 季度补充资料、Equinix 季度演示及 Colliers 2026 市场报告第13页，申万宏源研究",
    "note": "Digital Realty 披露预计稳定现金净营业收入相对预计投资。Equinix 披露过去四季现金毛利相对物业设备原值。公司间资产阶段和现金指标存在差异，数据作为各自项目口径的参照。DLR 10-Q 对预计稳定NOI注明扣除折旧及摊销，未提供与补充表现金收益率的桥接。Colliers 为市场承保区间，指标是首个稳定年度NOI除以总投入。公司共同披露期绘图，Equinix 2016Q1-2026Q3 的全段披露留在 ReturnDisclosures 工作表。"
})
ohio = next(sheet["rows"] for sheet in model["sheets"] if sheet["name"] == "AEP_Ohio")
contract_mw, floor_ratio, demand_rate, energy_rate, fixed_rate = [
    ohio[row - 1][1] for row in (2, 5, 6, 7, 8)
]
annual_kwh = ohio[8][1]["value"]
peaks = list(range(95, 126, 5))
calcs = [["月实际峰值 MW", "计费需量 MW", "原费率且保底", "仅按月峰值反事实"]]
actual = []
no_floor = []
for row, peak in enumerate(peaks, 2):
    billed = max(peak, contract_mw * floor_ratio)
    fixed_and_energy = 12 * fixed_rate + annual_kwh * energy_rate
    annual_observed = (billed * 1000 * demand_rate * 12 + fixed_and_energy) / 1_000_000
    annual_no_floor = (peak * 1000 * demand_rate * 12 + fixed_and_energy) / 1_000_000
    actual.append(annual_observed)
    no_floor.append(annual_no_floor)
    calcs.append([peak, {"formula": f"=MAX(A{row},AEP_Ohio!B2*AEP_Ohio!B5)", "value": billed},
                  {"formula": f"=(B{row}*AEP_Ohio!B6*12000+AEP_Ohio!B9*AEP_Ohio!B7+12*AEP_Ohio!B8)/1000000",
                   "value": annual_observed},
                  {"formula": f"=(A{row}*AEP_Ohio!B6*12000+AEP_Ohio!B9*AEP_Ohio!B7+12*AEP_Ohio!B8)/1000000",
                   "value": annual_no_floor}])
model["sheets"].append({"name": "OhioCalibration", "rows": calcs})
model["charts"].append({
    "id": "P10",
    "title": "俄亥俄输电及固定旧费受需量保底支撑",
    "unit": "百万美元/年",
    "labels": [str(peak) for peak in peaks],
    "type": "line",
    "x_title": "月峰值 MW（125 MW 合同）",
    "series": [
        {"name": calcs[0][2], "values": actual, "formulas": [f"=OhioCalibration!C{row}" for row in range(2, 9)]},
        {"name": calcs[0][3], "values": no_floor, "formulas": [f"=OhioCalibration!D{row}" for row in range(2, 9)]},
    ],
    "source": "AEP Ohio 2026年12月费率册第113-117及155页，申万宏源研究",
    "note": "100 MW IT、PUE 1.25、75%年负荷率和每月相同峰值的校准计算。包含 BTCR 需量与电量及两项客户固定费，月峰100 MW时约908万美元。假设无保底曲线仅用于衡量既有费率机制，未加入任何新法收费。专线、实际能源容量合同和其他附加费另计。"
})
transfer_header = ["州", "分配权重", "居民MWh", "工商业MWh", "居民售电收入 千美元", "工商业售电收入 千美元",
                   "居民户数", "年转移假设 美元", "数据中心账单变化 美元", "居民账单变化 美元",
                   "工商业账单变化 美元", "每居民户每月 美元", "居民 美分/kWh", "工商业 美分/kWh", "三方加总 美元"]
transfer_rows = [transfer_header]
with csv_path.with_name("region-r2-transfer.csv").open(encoding="utf-8") as file:
    for row, item in enumerate(csv.DictReader(file), 2):
        resident = float(item["res_reduction_usd_year"])
        commercial = float(item["ci_reduction_usd_year"])
        transfer = float(item["transfer_usd_year"])
        transfer_rows.append([
            item["state"], item["allocation_proxy"],
            *[float(item[key]) for key in ("res_MWh", "ci_MWh", "res_revenue_thousand_usd",
                                            "ci_revenue_thousand_usd", "res_accounts")],
            transfer,
            {"formula": f"=H{row}", "value": transfer},
            {"formula": f'=IF(B{row}="sales",-H{row}*C{row}/SUM(C{row}:D{row}),-H{row}*E{row}/SUM(E{row}:F{row}))', "value": -resident},
            {"formula": f"=-I{row}-J{row}", "value": -commercial},
            {"formula": f"=J{row}/G{row}/12", "value": -float(item["res_reduction_usd_month_account"])},
            {"formula": f"=J{row}/C{row}/10", "value": -float(item["res_reduction_cents_kwh"])},
            {"formula": f"=K{row}/D{row}/10", "value": -float(item["ci_reduction_cents_kwh"])},
            {"formula": f"=SUM(I{row}:K{row})", "value": 0},
        ])
transfer_rows.append(["EIA-861 2025 电力销售和收入统计。每户按公开公用事业账户，工商业可能含历史数据中心。转移金额为条件，分配权重未由监管机构核准。"])
model["sheets"].append({"name": "RegionTransfer", "rows": transfer_rows})
yield_evidence = json.loads(csv_path.with_name("development_yields_r3.json").read_text(encoding="utf-8"))
market_rows = [["类型", "机构或项目", "范围或区域", "下值 %", "上值 %", "公布口径", "原始链接", "原始定位"]]
for report in yield_evidence["market_benchmarks"]:
    market_rows.append(["市场资料", report["institution"], report["label"] + "；" + report["scope"],
                        report["pct_low"], report["pct_high"], report["metric"], report["source_url"], report["location"]])
for project in yield_evidence["project_benchmarks"]:
    market_rows.append(["公司项目", project["label"], project.get("territory", project.get("scope", "按公司披露")), project["pct_low"],
                        project["pct_high"], project["metric"] + (f'（{project["stated"]}）' if project.get("stated") else ""),
                        project["source_url"], project["location"]])
model["sheets"].append({"name": "MarketReturns", "rows": market_rows})

galaxy = yield_evidence["galaxy_helios_phase_ii"]
galaxy_rows = [["年", "预计租金 百万美元", "预计NOI 百万美元", "预计施工成本 百万美元",
                "预计NOI／施工成本 %", "期内说明", "租赁现金资料", "施工成本资料"],
               ["施工成本", None, None, galaxy["construction_cost_usd_m"], None, galaxy["cost_location"],
                galaxy["cashflow_url"], galaxy["cost_url"]]]
for row, item in enumerate(galaxy["annual_projections"], 3):
    galaxy_rows.append([item["year"], item["rent_usd_m"], item["noi_usd_m"],
                        {"formula": "=$D$2", "value": galaxy["construction_cost_usd_m"]},
                        {"formula": f"=C{row}/D{row}*100", "value": item["noi_usd_m"] / galaxy["construction_cost_usd_m"] * 100},
                        item["period_note"], galaxy["cashflow_url"], galaxy["cost_url"]])
model["sheets"].append({"name": "GalaxyForecast", "rows": galaxy_rows})
applied = yield_evidence["applied_digital_signed_campuses"]
applied_rows = [["园区", "地区", "租户", "关键IT MW", "租期 年", "合同价值 百万美元", "NOI利润率 %", "预算低 百万美元",
                 "预算高 百万美元", "年均固定租金 百万美元", "估算年NOI 百万美元", "收益下限 %", "收益上限 %",
                 "交付时段", "原始链接", "页码"],
                ["每MW施工预算 百万美元", None, None, None, None, None, None, 11, 13,
                 None, None, None, None, applied["source_date"], applied["source_url"], applied["location"]]]
for row, item in enumerate(applied["rows"], 3):
    applied_rows.append([
        item["campus"], item["region"], item["tenant"], item["critical_it_mw"], item["base_term_years"],
        item["base_lease_value_usd_m"], item["noi_margin_mid_pct"],
        {"formula": f"=D{row}*$H$2", "value": item["capex_low_usd_m"]},
        {"formula": f"=D{row}*$I$2", "value": item["capex_high_usd_m"]},
        {"formula": f"=F{row}/E{row}", "value": item["rent_yearly_usd_m"]},
        {"formula": f"=J{row}*G{row}/100", "value": item["noi_yearly_usd_m"]},
        {"formula": f"=K{row}/I{row}*100", "value": item["yield_low_pct"]},
        {"formula": f"=K{row}/H{row}*100", "value": item["yield_high_pct"]},
        item["delivery_window"], applied["source_url"], item["source_page"],
    ])
a = applied["aggregate"]
last = len(applied_rows)
subtotal = last + 1
applied_rows.append(["六园区施工预算与收益", None, None,
    {"formula": f"=SUM(D3:D{last})", "value": a["critical_it_mw"]}, None, None, None,
    {"formula": f"=SUM(H3:H{last})", "value": a["capex_low_usd_m"]},
    {"formula": f"=SUM(I3:I{last})", "value": a["capex_high_usd_m"]},
    {"formula": f"=SUM(J3:J{last})", "value": a["rent_yearly_usd_m"]},
    {"formula": f"=SUM(K3:K{last})", "value": a["noi_yearly_usd_m"]},
    {"formula": f"=K{subtotal}/I{subtotal}*100", "value": a["yield_low_pct"]},
    {"formula": f"=K{subtotal}/H{subtotal}*100", "value": a["yield_high_pct"]}])
applied_rows.append([applied["scope"]])
model["sheets"].append({"name": "AppliedSignedCampuses", "rows": applied_rows})
model["charts"].sort(key=lambda spec: spec["id"])
output_path.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
