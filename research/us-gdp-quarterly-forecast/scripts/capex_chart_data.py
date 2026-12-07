"""Extract the previously run investment-only cases for R5 charts."""
import csv
from math import isclose
from statistics import mean

CASES = ("-20", "0", "25", "50", "minus10pp", "base")
QUARTER_CASES = ("base", "50", "25", "0")
ANNUAL_CSV = "capex_sensitivity_chart_annual.csv"
QUARTER_CSV = "capex_sensitivity_chart_quarterly.csv"


def prepare(directory):
    def extract(file, period):
        with (directory / file).open(encoding="utf-8-sig", newline="") as source:
            rows = [r for r in csv.DictReader(source) if float(r["stock_drop_pct"]) == 0]
        index = {(r["investment_case"], r[period]): r for r in rows}
        assert len(index) == len(rows) and {case for case, _ in index} == set(CASES)
        return index

    def save(file, rows):
        with (directory / file).open("w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    inputs = extract("ai_stress_inputs.csv", "quarter")
    annual = extract("ai_stress_annual.csv", "year")
    quarterly = extract("ai_stress_quarterly.csv", "quarter")
    periods = ["2026Q4"] + [f"{year}Q{q}" for year in (2027,2028,2029) for q in range(1,5)]
    reference = inputs["base","2027Q4"]
    initial = quarterly["base","2026Q4"]
    rows = []
    for case in CASES:
        end = inputs[case,"2027Q4"]
        growth = end["ai_investment_growth_2027_pct"]
        amount = end["ai_real_2027_bn"]
        assert isclose(mean(float(inputs[case,q]["ai_real_bn"]) for q in periods[1:5]),float(amount))
        assert quarterly[case,"2026Q4"]["gdp_level_bn"] == initial["gdp_level_bn"]
        for t in periods:
            r, base = inputs[case,t], inputs["base",t]
            assert all(r[k] == base[k] for k in ("ai_stock_price_vs_base","wealth_ai_saar_bn","wealth_all_saar_bn"))
            wedge = float(end["ai_real_bn"])/float(reference["ai_real_bn"])-1
            factor = min(periods.index(t),4)/4
            assert isclose(float(r["ai_real_bn"])/float(base["ai_real_bn"])-1,wedge*factor,abs_tol=1e-10)
        row = dict(investment_case=case, ai_growth_2027_pct=growth, ai_real_2027_bn=amount, status="conditional",
                   stock_drop_pct=0, relative_capex_2027q4_pct=100*wedge)
        for year in ("2027","2028"):
            a = annual[case,year]
            for source, key in (("gdp_calendar_pct","gdp"),("gdp_growth_diff_pp","diff"),
                                ("gdp_level_diff_pct","level_diff"),("gdp_level_diff_bn","level_diff_bn")):
                row[f"{key}_{year}"] = a[source]
        rows.append(row)
    q_rows = []
    for t in periods:
        row = dict(quarter=t,status="nowcast" if t=="2026Q4" else "conditional",stock_drop_pct=0)
        for case in QUARTER_CASES:
            r = quarterly[case,t]
            row[f"gdp_{case}"] = r["gdp_qoq_saar_pct"]
            row[f"level_diff_{case}"] = r["gdp_level_diff_pct"]
        q_rows.append(row)
    save(ANNUAL_CSV, rows)
    save(QUARTER_CSV, q_rows)
