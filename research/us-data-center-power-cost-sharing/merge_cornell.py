"""Append the Cornell public-data chart and its editable input sheet to the model."""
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
    "unit": "十亿美元", "labels": [str(year) for year in years], "type": "bar",
    "series": [
        {"name": summary[0][item + 1], "values": [data[year][item] if len(grid_by_year[year]) == 4 else None for year in years],
         "formulas": [f"=Cornell!{col}{row}" for row in range(2, 8)]}
        for item, col in enumerate("BC")
    ],
    "source": "Nature Energy（doi:10.1038/s41560-026-02163-x）；Zenodo 23019736；申万宏源研究",
    "note": "PJM、MISO、CAISO 和 ERCOT。成本对应论文公共基础设施样本和模型归因，分摊沿用作者流向图归一口径。2021年缺CAISO，四区合计留空。两组序列差额是历史归因与分摊的差额。"
})
output_path.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
