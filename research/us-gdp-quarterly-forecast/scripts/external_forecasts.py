"""Preserve timing and growth definitions of public forecasts. Run offline."""
from pathlib import Path
import csv
import json
import re

from openpyxl import load_workbook
from lxml import html
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]
RAW = PROJECT / "data" / "external" / "raw"
FORECAST_SOURCES = {
    "SPF": ("2026-11-16", "https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/spf-q4-2026"),
    "GDPNow": ("2026-12-01", "https://www.atlantafed.org/research-and-data/data/gdpnow/current-and-past-gdpnow-commentaries"),
    "SEP": ("2026-09-16", "https://www.federalreserve.gov/monetarypolicy/fomcprojtabl20260916.htm"),
    "CBO": ("2026-02-11", "https://www.cbo.gov/system/files/2026-02/51135-2026-02-Economic-Projections.xlsx"),
    "IMF": ("2026-10-13", "https://www.imf.org/external/datamapper/api/v1/NGDP_RPCH/USA"),
    "OECD": ("2026-12-04", "https://www.oecd.org/en/publications/oecd-economic-outlook-volume-2026-issue-2_7d1b78b8-en/full-report/united-states_0fee3590.html"),
}

rows = []
def add(institution, period, metric, value, note):
    date, url = FORECAST_SOURCES[institution]
    rows.append(dict(institution=institution, vintage_date=date, period=period,
                     metric=metric, value=value, source_url=url, note=note))

def visible_text(file):
    return " ".join(html.parse(RAW / file).getroot().text_content().split())

spf = html.parse(RAW / "spf_q4_2026.html")
for tr in spf.xpath("(//table)[1]//tr"):
    tds = [" ".join(td.text_content().split()) for td in tr.xpath("td|th")]
    if len(tds) < 3:
        continue
    period = tds[0].replace(":", "")
    if not re.fullmatch(r"20[0-9]{2}(Q[1-4])?", period):
        continue
    is_quarter = "Q" in period
    add("SPF", period, "qoq_saar_pct" if is_quarter else "calendar_yoy_pct", float(tds[2]),
        "发布摘要中位数；季度、年度由受访者各自预测分布取中位数。")

gdpnow = visible_text("atlantafed.html")
pattern = r"fourth quarter of 2026 is ([\d.]+) percent on December 1"
nowcast_match = re.search(pattern, gdpnow)
assert nowcast_match
add("GDPNow", "2026Q4", "qoq_saar_pct", float(nowcast_match.group(1)),
    "12月1日实时估计；官方下一次更新为12月8日。")

sep = html.parse(RAW / "sep_20260916.html")
for tr in sep.xpath("(//table)[1]//tr"):
    tds = [" ".join(td.text_content().split()) for td in tr.xpath("td|th")]
    if not tds or tds[0] != "Change in real GDP":
        continue
    for period, value in zip(("2026", "2027", "2028", "2029", "long_run"), tds[1:6]):
        add("SEP", period, "q4q4_pct" if period != "long_run" else "long_run_pct",
            float(value), "FOMC参与者中位数；第四季度同比口径。")
w = load_workbook(RAW / "cbo_20260211.xlsx", data_only=True, read_only=True)
quarterly = list(w["1. Quarterly"].values)
annual = list(w["2. Calendar Year"].values)
levels = {}
for q, level, growth in zip(quarterly[6][2:], quarterly[12][2:], quarterly[13][2:]):
    if not (isinstance(q, str) and re.fullmatch(r"20[0-9]{2}Q[1-4]", q) and isinstance(level, (int,float))):
        continue
    levels[q] = level
    if "2026Q4" <= q <= "2029Q4":
        add("CBO", q, "qoq_saar_pct", growth, "1. Quarterly 第14行；直接公布。")
        add("CBO", q, "level_real_bn_saar", level, "1. Quarterly 第13行；2017链式美元，十亿，季调折年。")
for yr, level, growth in zip(annual[6][2:], annual[12][2:], annual[13][2:]):
    if str(yr) not in {"2026","2027","2028","2029"}:
        continue
    add("CBO", str(yr), "calendar_yoy_pct", growth, "2. Calendar Year 第14行；直接公布。")
    y = int(yr)
    q4q4 = 100 * (levels[f"{y}Q4"] / levels[f"{y-1}Q4"] - 1)
    add("CBO", str(yr), "q4q4_pct", q4q4, "1. Quarterly公开第13行数量水平计算；保留原表精度。")

imf = json.loads((RAW / "imf_growth.json").read_text())
for yr in ["2026","2027","2028","2029"]:
    add("IMF", yr, "calendar_yoy_pct", float(imf["values"]["NGDP_RPCH"]["USA"][yr]),
        "2026年10月WEO，DataMapper现行快照。")
oecd = visible_text("oecd_us_20261204.html")
for yr, value in [("2026",2.5),("2027",2.4),("2028",2.2)]:
    add("OECD", yr, "calendar_yoy_pct", value, "2026年12月4日巴黎发布，12月5日北京时间截点前。")
assert "2.4%" in oecd and "2.2%" in oecd
assert len({(r["institution"],r["period"],r["metric"]) for r in rows}) == len(rows)
assert next(r["value"] for r in rows if r["institution"]=="GDPNow") == 3.1
assert sum(r["institution"]=="SPF" for r in rows)==9
df = pd.DataFrame(rows)
df.to_csv(PROJECT / "data" / "external.csv", index=False)
print(f"Written {len(df)} records")
print(df.query("metric in ['calendar_yoy_pct','q4q4_pct']").pivot_table(
    index=["metric","institution"],columns="period",values="value").round(3).to_string())
