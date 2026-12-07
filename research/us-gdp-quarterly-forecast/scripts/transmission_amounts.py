"""Amounts and GDP consequences for the controlled AI transmission paths."""
from pathlib import Path
import json

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PREVIOUS_STUDY = ROOT.parent / "ai-wealth-effect"
ANCHOR = "2026Q4"
FIRST = "2027Q1"
LAST = "2029Q4"


def read(name):
    return pd.read_csv(DATA / f"{name}.csv", encoding="utf-8-sig")


def path(frame, scenario, period="quarter"):
    selected = frame.loc[frame["scenario"].eq(scenario)].set_index(period)
    if selected.empty or not selected.index.is_unique:
        raise ValueError(f"Expected a unique {scenario} path by {period}")
    return selected.sort_index()


def save(frame, name):
    frame.to_csv(DATA / f"{name}.csv", index=frame.index.name is not None)


def with_year(frame):
    return (
        frame.loc[FIRST:LAST]
        .assign(year=lambda rows: rows.index.str[:4].astype(int))
        .groupby("year")
    )


def investment(inputs, forecast, shocks, gdp_annual):
    columns = [
        "status", "ai_estimate_status", "version", "ai_investment_gross_pp",
        "ai_import_pp", "ai_direct_pp",
    ]
    q = path(forecast, "base")[columns].loc["2022Q1":LAST].copy()
    q["ai_investment_real_saar_bn"] = inputs["ai_gross_bn"]
    q["ai_import_real_saar_bn"] = inputs["ai_import_bn"]
    q["ai_domestic_real_saar_bn"] = q["ai_investment_real_saar_bn"] - q["ai_import_real_saar_bn"]
    np.testing.assert_allclose(q["ai_investment_gross_pp"] + q["ai_import_pp"], q["ai_direct_pp"], atol=1e-12)
    assert q.index.tolist() == pd.period_range("2022Q1", LAST, freq="Q").astype(str).tolist()
    assert q.notna().all().all()
    save(q, "ai_investment_mechanism_quarterly")

    comparison = path(shocks, "I")
    cases = pd.DataFrame({
        "base_ai_investment_real_saar_bn": inputs["ai_gross_bn"],
        "scenario_ai_investment_real_saar_bn": comparison["ai_real_bn"],
        "base_ai_import_real_saar_bn": inputs["ai_import_bn"],
        "scenario_ai_import_real_saar_bn": comparison["ai_import_bn"],
    }).loc[ANCHOR:LAST]
    cases["ai_investment_loss_saar_bn"] = cases["base_ai_investment_real_saar_bn"] - cases["scenario_ai_investment_real_saar_bn"]
    cases["ai_import_saving_saar_bn"] = cases["base_ai_import_real_saar_bn"] - cases["scenario_ai_import_real_saar_bn"]
    cases["ai_domestic_loss_saar_bn"] = cases["ai_investment_loss_saar_bn"] - cases["ai_import_saving_saar_bn"]
    cases["status"] = q["status"]
    save(cases, "ai_investment_shock_mechanism_quarterly")

    assert with_year(cases).size().eq(4).all()
    annual = with_year(cases).mean(numeric_only=True)
    annual.columns = annual.columns.str.replace("_real_saar_bn", "_bn").str.replace("_saar_bn", "_bn")
    benchmark = inputs.loc["2026Q1":ANCHOR, "ai_gross_bn"].mean()
    for prefix in ("base", "scenario"):
        level = annual[f"{prefix}_ai_investment_bn"]
        previous = level.shift(fill_value=benchmark)
        annual[f"{prefix}_ai_investment_growth_pct"] = 100 * (level / previous - 1)
    annual["ai_investment_growth_change_pp"] = (
        annual["scenario_ai_investment_growth_pct"] - annual["base_ai_investment_growth_pct"]
    )
    annual["ai_investment_level_change_pct"] = -100 * annual["ai_investment_loss_bn"] / annual["base_ai_investment_bn"]
    gdp = path(gdp_annual, "I", "year")
    annual["gdp_level_loss_bn"] = -gdp["gdp_level_diff_bn"]
    annual["gdp_growth_loss_pp"] = -gdp["gdp_growth_diff_pp"]
    annual["scenario_gdp_growth_pct"] = gdp["gdp_calendar_pct"]
    annual["base_gdp_growth_pct"] = path(gdp_annual, "B", "year")["gdp_calendar_pct"]
    annual["cumulative_real_output_loss_bn"] = -gdp["cumulative_real_output_diff_bn"]
    annual.at[2027, "growth_target_reference_2026_ai_bn"] = benchmark
    np.testing.assert_allclose(annual.at[2027, "ai_investment_growth_change_pp"], -10., atol=1e-9)
    growth_factors = cases[["base_ai_investment_real_saar_bn","scenario_ai_investment_real_saar_bn"]].pct_change()
    np.testing.assert_allclose(growth_factors.iloc[:,0].loc["2028Q1":], growth_factors.iloc[:,1].loc["2028Q1":], atol=1e-12)
    save(annual, "ai_investment_mechanism_annual")
    return q, annual


def wealth(inputs, stocks, market, gdp_quarterly, gdp_annual, params):
    stressed = path(stocks, "W")
    base_prices = path(market, "base")
    marks = path(market, "W")
    gdp = path(gdp_quarterly, "W")
    date = pd.period_range(ANCHOR, LAST, freq="Q").astype(str)
    q = pd.DataFrame(index=pd.Index(date, name="quarter"))
    q["status"] = gdp["status"]
    q["base_equity_basket_nominal_bn"] = base_prices["end_ai_basket_bn"]
    q.at[ANCHOR, "base_equity_basket_nominal_bn"] = base_prices.at[FIRST, "open_ai_basket_bn"]
    q["stressed_equity_basket_nominal_bn"] = marks["end_ai_basket_bn"]
    q.at[ANCHOR, "stressed_equity_basket_nominal_bn"] = q.at[ANCHOR, "base_equity_basket_nominal_bn"]
    q["wealth_gap_nominal_bn"] = q["base_equity_basket_nominal_bn"] - q["stressed_equity_basket_nominal_bn"]
    q["pce_deflator_2017_1"] = inputs["pce_price"]
    q["wealth_gap_real_bn"] = q["wealth_gap_nominal_bn"] / q["pce_deflator_2017_1"]
    q["wealth_full_pce_loss_saar_bn"] = params["mpc"] * q["wealth_gap_real_bn"]
    q["wealth_real_pce_loss_saar_bn"] = inputs["wealth_all_saar_bn"] - stressed["wealth_all_saar_bn"]
    q["wealth_pce_import_saving_saar_bn"] = inputs["wealth_all_import_saar_bn"] - stressed["wealth_all_import_saar_bn"]
    q["wealth_domestic_pce_loss_saar_bn"] = q["wealth_real_pce_loss_saar_bn"] - q["wealth_pce_import_saving_saar_bn"]
    q["gdp_level_loss_saar_bn"] = -gdp["gdp_level_diff_bn"]
    q["gdp_growth_loss_pp"] = -gdp["gdp_growth_diff_pp"]
    q["wealth_real_pce_loss_this_quarter_bn"] = q["wealth_real_pce_loss_saar_bn"] / 4
    q["gdp_level_loss_this_quarter_bn"] = q["gdp_level_loss_saar_bn"] / 4
    q["wealth_response_phase_count"] = np.arange(len(q))
    np.testing.assert_allclose(q.loc[FIRST:, "wealth_gap_nominal_bn"], -marks["ai_price_shock_gap_bn"], atol=1e-8)
    np.testing.assert_allclose(q["wealth_real_pce_loss_saar_bn"],
        np.convolve(q["wealth_full_pce_loss_saar_bn"], params["weights"])[:len(q)], atol=1e-8)
    np.testing.assert_allclose(q["wealth_real_pce_loss_saar_bn"],
        (inputs["wealth_ai_saar_bn"] - stressed["wealth_ai_saar_bn"]).reindex(q.index), atol=1e-8)
    np.testing.assert_allclose(q["wealth_domestic_pce_loss_saar_bn"],
                               params["domestic"] * q["wealth_real_pce_loss_saar_bn"], atol=1e-8)
    assert q.notna().all().all()
    save(q, "ai_wealth_mechanism_quarterly")

    annual = with_year(q)[["wealth_real_pce_loss_saar_bn", "wealth_pce_import_saving_saar_bn",
                           "wealth_domestic_pce_loss_saar_bn", "wealth_full_pce_loss_saar_bn"]].mean()
    annual.columns = annual.columns.str.replace("_saar_bn", "_bn")
    annual["q4_wealth_gap_nominal_bn"] = with_year(q)["wealth_gap_nominal_bn"].last()
    annual["q4_wealth_gap_real_bn"] = with_year(q)["wealth_gap_real_bn"].last()
    gdp_y = path(gdp_annual, "W", "year")
    annual["gdp_level_loss_bn"] = -gdp_y["gdp_level_diff_bn"]
    annual["gdp_growth_loss_pp"] = -gdp_y["gdp_growth_diff_pp"]
    annual["scenario_gdp_growth_pct"] = gdp_y["gdp_calendar_pct"]
    annual["base_gdp_growth_pct"] = path(gdp_annual, "B", "year")["gdp_calendar_pct"]
    annual["cumulative_real_output_loss_bn"] = -gdp_y["cumulative_real_output_diff_bn"]
    np.testing.assert_allclose(annual["gdp_level_loss_bn"], with_year(q)["gdp_level_loss_this_quarter_bn"].sum(), atol=1e-8)
    np.testing.assert_allclose(annual["wealth_real_pce_loss_bn"], with_year(q)["wealth_real_pce_loss_this_quarter_bn"].sum(), atol=1e-8)
    save(annual, "ai_wealth_mechanism_annual")
    return q, annual


def basket_coverage(base_market):
    prior = pd.read_csv(PREVIOUS_STUDY / "data/ai_attribution_firm_quarter.csv", encoding="utf-8-sig")
    firms = prior.loc[prior["date"].eq("2026-10-01")].set_index("ticker")
    roles = pd.read_csv(PREVIOUS_STUDY / "data/raw/ai_exposure_rules.csv").set_index("ticker")
    quotes = pd.read_csv(DATA / "raw/ai_wealth/market_cutoff_20261204.csv").set_index("asset")
    us_open = read("ai_wealth_market_update").set_index("metric").at["opening_us_listed_bn", "value"]
    official_names = {
        "AMD": "AMD", "AMZN": "Amazon", "AVGO": "Broadcom", "GOOG": "Alphabet",
        "META": "Meta Platforms", "MSFT": "Microsoft", "NVDA": "NVIDIA", "ORCL": "Oracle",
    }
    result = pd.DataFrame(index=firms.index)
    result["company"] = result.index.map(official_names)
    result["role"] = roles["role"]
    result["issuer_link"] = roles["issuer_link"]
    result["opening_household_exposure_nominal_bn"] = firms["market_weight"] * us_open
    final_factor = (1 + firms["price_return"]) * (quotes["2026-12-04"] / quotes["2026-12-03"])
    result["cutoff_household_exposure_nominal_bn"] = result["opening_household_exposure_nominal_bn"] * final_factor
    assert len(result) == 8 and result.notna().all().all()
    np.testing.assert_allclose(result["cutoff_household_exposure_nominal_bn"].sum(),
                               base_market.at[FIRST, "open_ai_basket_bn"], atol=1e-8)
    save(result.reset_index().sort_values("cutoff_household_exposure_nominal_bn", ascending=False),
         "ai_wealth_basket_coverage")


def main():
    stocks = read("ai_wealth_paths")
    inputs = path(stocks, "base")
    market = read("ai_wealth_market_scenarios")
    params = json.loads((DATA / "wealth_calibration.json").read_text())["center"]
    forecast = read("quarterly_ai_bridge")
    gdp_quarterly = read("ai_shock_quarterly")
    gdp_annual = read("ai_shock_annual")
    invest_q, invest_y = investment(inputs, forecast, read("ai_shock_inputs"), gdp_annual)
    wealth_q, wealth_y = wealth(inputs, stocks, market, gdp_quarterly, gdp_annual, params)
    basket_coverage(path(market, "base"))
    print("Quarterly gross/import/net identities, W stock-to-flow convolution and calendar-year timing passed.")
    print("2026Q3 AI gross/import/net (pp):",
          invest_q.loc["2026Q3", ["ai_investment_gross_pp", "ai_import_pp", "ai_direct_pp"]].to_list())
    print("2027 I amounts:", invest_y.loc[2027, ["ai_investment_loss_bn", "ai_import_saving_bn",
                                                "ai_domestic_loss_bn", "gdp_level_loss_bn",
                                                "gdp_growth_loss_pp"]].to_list())
    print("2027Q1 W amounts:", wealth_q.loc[FIRST, ["wealth_gap_nominal_bn", "wealth_gap_real_bn",
                                                   "wealth_full_pce_loss_saar_bn"]].to_list())
    print("2027-2028 W amounts:")
    print(wealth_y.loc[2027:2028, ["wealth_real_pce_loss_bn", "wealth_domestic_pce_loss_bn",
                                   "gdp_level_loss_bn", "gdp_growth_loss_pp"]].to_string())


if __name__ == "__main__":
    main()
