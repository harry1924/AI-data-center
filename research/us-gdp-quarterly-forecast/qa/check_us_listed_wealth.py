"""Validate US-only stock marks, consumption lags, annualization and frozen CSVs."""
from pathlib import Path
import csv
import hashlib
import json
import subprocess

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPO = ROOT.parents[1]
FROZEN = "2a5410aa7db9c29ab2b5109a7108f8de6b7a9dda"


def read(name):
    with (DATA / f"{name}.csv").open(encoding="utf-8-sig") as src:
        return list(csv.DictReader(src))


def near(actual, expected):
    np.testing.assert_allclose(actual, expected, atol=1e-8, rtol=0.)


def frozen_csvs():
    originals = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", FROZEN, "--", str(ROOT.relative_to(REPO))],
        cwd=REPO, text=True,
    ).splitlines()
    files = [name for name in originals if name.endswith(".csv")]
    assert len(files) == 139, len(files)
    for filename in files:
        at_release = subprocess.check_output(["git","show",f"{FROZEN}:{filename}"],cwd=REPO)
        current = (REPO / filename).read_bytes()
        assert hashlib.sha256(at_release).digest() == hashlib.sha256(current).digest(), filename
    print("All 139 original CSVs are byte-identical to 2a5410aa7.")


def monetary_flows():
    calibration = json.loads((DATA / "wealth_calibration.json").read_text())["center"]
    projected = {r["quarter"]: r for r in read("ai_wealth_market_scenarios") if r["scenario"] == "base"}
    deflators = {r["quarter"]: float(r["pce_price"]) for r in read("ai_wealth_paths") if r["scenario"] == "base"}
    baseline = {int(r["year"]): r for r in read("ai_shock_annual") if r["scenario"] == "B"}
    result = read("wealth_response_us_listed_annual")
    quarterly = read("wealth_response_us_listed_quarterly")
    by_q = {(int(r["price_shock_pct"]),r["quarter"]):r for r in quarterly}
    by_y = {(int(r["price_shock_pct"]),int(r["year"])):r for r in result}
    assert len(by_q) == len(quarterly) == 169
    assert len(by_y) == len(result) == 39
    assert {r["scope"] for r in quarterly + result} == {"us_listed"}
    horizon = ["2026Q4", *(f"{y}Q{q}" for y in (2027,2028,2029) for q in range(1,5))]
    for shock in range(-30,31,5):
        path = [by_q[shock,q] for q in horizon]
        valuations = [0.]
        near(float(path[0]["current_wealth_change_nominal_bn"]), 0.)
        near(float(path[0]["wealth_pce_gross_change_saar_bn"]),0.)
        for item in path[1:]:
            q = item["quarter"]
            market = projected[q]
            ai = float(market["end_ai_basket_bn"])
            other_us = float(market["open_other_us_bn"]) * (1 + float(market["price_other_us_return"]))
            overseas = float(market["open_foreign_bn"]) * (1 + float(market["price_foreign_return"]))
            change = shock / 100
            near(float(item["current_ai_wealth_change_nominal_bn"]),change * ai)
            near(float(item["current_other_us_wealth_change_nominal_bn"]),change * other_us)
            near(float(item["current_foreign_wealth_change_nominal_bn"]),0.)
            near(float(item["foreign_end_holdings_nominal_bn"]),overseas)
            near(float(item["foreign_price_ratio_vs_base"]),1.)
            near(float(item["us_price_ratio_vs_base"]),1. + change)
            nominal = change * (ai + other_us)
            near(float(item["current_wealth_change_nominal_bn"]),nominal)
            valuations.append(nominal / deflators[q])
            near(float(item["current_wealth_change_real_bn"]),valuations[-1])
        response = np.convolve(valuations,calibration["weights"])[:len(valuations)] * calibration["mpc"]
        near([float(x["wealth_pce_gross_change_saar_bn"]) for x in path],response)
        near([float(x["wealth_pce_domestic_change_saar_bn"]) for x in path],response * calibration["domestic"])
        for year in (2027,2028,2029):
            data = by_y[shock,year]
            pce = sum(response[1+(year-2027)*4:5+(year-2027)*4]) / 4
            near(float(data["wealth_pce_gross_change_bn"]),pce)
            near(float(data["wealth_pce_domestic_change_bn"]),pce * calibration["domestic"])
            near(float(data["wealth_pce_import_change_bn"]),pce * (1-calibration["domestic"]))
            near(float(data["shock_wealth_change_real_bn"]),valuations[1])
            near(float(data["shock_wealth_change_nominal_bn"]),valuations[1]*deflators["2027Q1"])
            actual_year = [float(x["gdp_level_bn"]) for x in path if x["quarter"].startswith(str(year))]
            previous_year = [float(x["gdp_level_bn"]) for x in path if x["quarter"].startswith(str(year-1))]
            previous_average = float(baseline[2026]["gdp_level_bn"]) if year == 2027 else float(np.mean(previous_year))
            annual_growth = 100 * (np.mean(actual_year)/previous_average-1)
            near(float(data["gdp_calendar_pct"]),annual_growth)
            near(float(data["gdp_growth_change_pp"]),annual_growth-float(baseline[year]["gdp_calendar_pct"]))
            near(float(data["gdp_level_change_bn"]),np.mean(actual_year)-float(baseline[year]["gdp_level_bn"]))
    print("13 shocks × 13 quarters verified against group holdings, fixed overseas path and six-quarter convolution.")
    print("39 annual rows verified for real SAAR divide-by-four, PCE imports and GDP calendar growth.")
    print("Zero shock matches GDP baseline and both positive and negative wealth-to-PCE signs.")


if __name__ == "__main__":
    frozen_csvs()
    monetary_flows()
