"""Derive R3-03 chart inputs without changing frozen GDP or wealth calculations."""
from pathlib import Path
import json

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PREVIOUS_STUDY = ROOT.parent / "ai-wealth-effect" / "data"
BEGIN = pd.Period("2022Q1")
LAST_ACTUAL = pd.Period("2026Q3")
NOWCAST = LAST_ACTUAL + 1
LAST = pd.Period("2029Q4")
DISPLAY = pd.period_range(BEGIN, LAST, freq="Q")
HISTORICAL = pd.period_range(BEGIN, NOWCAST, freq="Q")
CUTOFF = "2026-12-04"


def read(source, **kwargs):
    return pd.read_csv(source, encoding="utf-8-sig", float_precision="round_trip", **kwargs)


def base_path(source):
    frame = read(source)
    base = frame.loc[frame["scenario"].eq("base")].copy()
    base["quarter"] = pd.PeriodIndex(base["quarter"], freq="Q")
    return base.set_index("quarter").sort_index()


def market_series():
    monthly = read(PREVIOUS_STUDY / "raw/market_monthly_close.csv", index_col="date")
    dates = read(PREVIOUS_STUDY / "raw/market_actual_close_dates.csv", index_col="date")
    monthly.index = pd.PeriodIndex(monthly.index, freq="Q")
    dates.index = pd.PeriodIndex(dates.index, freq="Q")
    quarter_close = monthly.groupby(level=0).last()
    quarter_close_date = dates.groupby(level=0).last()
    quotes = read(DATA / "raw/ai_wealth/market_cutoff_20261204.csv", index_col="asset")
    for instrument in quotes.index.intersection(quarter_close.columns):
        np.testing.assert_allclose(quarter_close.at[NOWCAST, instrument], quotes.at[instrument, "2026-12-03"],
                                   atol=1e-8, rtol=0.)
        quarter_close.at[NOWCAST, instrument] = quotes.at[instrument, CUTOFF]
        quarter_close_date.at[NOWCAST, f"{instrument}_observed"] = CUTOFF
    sp500_close = quarter_close.loc[HISTORICAL, "GSPC"].copy()
    sp500_date = quarter_close_date.loc[HISTORICAL, "GSPC_observed"]
    fred = read(PREVIOUS_STUDY / "raw/SP500.csv", index_col="observation_date")["SP500"]
    verified = fred.reindex(sp500_date.loc[:LAST_ACTUAL].tolist())
    assert verified.notna().all()
    np.testing.assert_allclose(verified, sp500_close.loc[:LAST_ACTUAL], rtol=0., atol=.025)
    sp500_close.loc[:LAST_ACTUAL] = verified.to_numpy()

    measures = read(PREVIOUS_STUDY / "ai_attribution_firm_quarter.csv")
    measures["quarter"] = pd.PeriodIndex(measures["date"], freq="Q")
    measures = measures.loc[measures["quarter"].isin(HISTORICAL)].copy()
    firms = ["AMD", "AMZN", "AVGO", "GOOG", "META", "MSFT", "NVDA", "ORCL"]
    assert measures.groupby("quarter")["ticker"].agg(lambda a: sorted(a) == firms).all()
    assert (measures["shares_filed"] < measures["date"]).all()
    exposures = read(PREVIOUS_STUDY / "equity_inputs.csv")
    exposure_index = pd.PeriodIndex(exposures["date"], freq="Q")
    us_opening = exposures.set_index(exposure_index)["us_eligible_opening_bn"]
    measures["opening_price"] = [quarter_close.at[quarter - 1, ticker]
                                 for quarter, ticker in zip(measures["quarter"], measures["ticker"])]
    measures["closing_price"] = [quarter_close.at[quarter, ticker]
                                 for quarter, ticker in zip(measures["quarter"], measures["ticker"])]
    measures["closing_price_date"] = [quarter_close_date.at[quarter, f"{ticker}_observed"]
                                      for quarter, ticker in zip(measures["quarter"], measures["ticker"])]
    measures["covered_price_return"] = measures["closing_price"] / measures["opening_price"] - 1
    pre = measures["quarter"] < NOWCAST
    np.testing.assert_allclose(measures.loc[pre, "covered_price_return"], measures.loc[pre, "price_return"],
                               atol=1e-10, rtol=0.)
    present = measures.loc[~pre].set_index("ticker")
    updated_return = (1 + present["price_return"]) * (quotes[CUTOFF] / quotes["2026-12-03"]).reindex(present.index) - 1
    np.testing.assert_allclose(present["covered_price_return"], updated_return, atol=1e-10, rtol=0.)
    measures["basket_weight"] = measures["market_weight"] / measures.groupby("quarter")["market_weight"].transform("sum")
    measures["basket_return_contribution"] = measures["basket_weight"] * measures["covered_price_return"]
    measures["resident_opening_holdings_nominal_bn"] = measures["quarter"].map(us_opening) * measures["market_weight"]
    measures["resident_closing_holdings_nominal_bn"] = (
        measures["resident_opening_holdings_nominal_bn"] * (1 + measures["covered_price_return"])
    )
    weight_columns = [
        "quarter", "ticker", "shares_filed", "accession", "market_weight", "basket_weight",
        "opening_price", "closing_price", "closing_price_date", "covered_price_return",
        "basket_return_contribution", "resident_opening_holdings_nominal_bn",
        "resident_closing_holdings_nominal_bn",
    ]
    assert len(measures) == 8 * len(HISTORICAL)
    np.testing.assert_allclose(measures.groupby("quarter")["basket_weight"].sum(), 1.)
    measures[weight_columns].to_csv(DATA / "ai_wealth_history_basket_weights.csv", index=False)

    returns = measures.groupby("quarter")["basket_return_contribution"].sum()
    holdings = measures.groupby("quarter")["resident_closing_holdings_nominal_bn"].sum()
    forecast = base_path(DATA / "ai_wealth_market_scenarios.csv")
    np.testing.assert_allclose(holdings.at[NOWCAST], forecast.at[NOWCAST + 1, "open_ai_basket_bn"], atol=1e-8)
    returns = pd.concat([returns, forecast["price_ai_return"]]).loc[DISPLAY]
    holdings = pd.concat([holdings, forecast["end_ai_basket_bn"]]).loc[DISPLAY]
    basket = (1 + returns).cumprod()
    return pd.DataFrame({
        "sp500_price_index": 100 * (sp500_close / sp500_close.at[BEGIN]),
        "ai_basket_price_index": 100 * (basket / basket.at[BEGIN]),
        "sp500_close_price": sp500_close,
        "market_close_date": sp500_date,
        "ai_basket_price_return_pct": 100 * returns,
        "ai_basket_holdings_nominal_bn": holdings,
    }, index=DISPLAY)


def main():
    data = market_series()
    data.index.name = "quarter"
    outcomes = base_path(DATA / "quarterly_ai_bridge.csv").loc[DISPLAY]
    wealth = base_path(DATA / "ai_wealth_paths.csv")
    data["status"] = outcomes["status"]
    data["market_status"] = np.select([data.index <= LAST_ACTUAL, data.index == NOWCAST],
                                     ["historical_price", "partial_quarter_price"], default="forecast_assumption")
    data["sp500_status"] = np.select([data.index <= LAST_ACTUAL, data.index == NOWCAST],
                                    ["historical_price", "partial_quarter_price"], default="no_forecast")
    data["wealth_status"] = np.select([data.index <= LAST_ACTUAL, data.index == NOWCAST],
                                     ["historical_model_estimate", "nowcast_estimate"], default="forecast_estimate")
    data["version"] = outcomes["version"]
    data["wealth_ai_valuation_nominal_bn"] = wealth["gain_ai_bn"]
    data["wealth_all_listed_valuation_nominal_bn"] = wealth["gain_resident_listed_bn"]
    data["wealth_ai_effective_real_bn"] = wealth["wealth_ai_stock_real_bn"]
    data["wealth_all_effective_real_bn"] = wealth["wealth_all_stock_real_bn"]
    data["wealth_ai_pce_real_saar_bn"] = wealth["wealth_ai_saar_bn"]
    data["wealth_all_pce_real_saar_bn"] = wealth["wealth_all_saar_bn"]
    data["wealth_ai_pce_import_saar_bn"] = wealth["wealth_ai_import_saar_bn"]
    data["wealth_all_pce_import_saar_bn"] = wealth["wealth_all_import_saar_bn"]
    data["wealth_ai_pce_domestic_saar_bn"] = data["wealth_ai_pce_real_saar_bn"] - data["wealth_ai_pce_import_saar_bn"]
    data["wealth_all_pce_domestic_saar_bn"] = data["wealth_all_pce_real_saar_bn"] - data["wealth_all_pce_import_saar_bn"]
    data["wealth_ai_gdp_growth_pp"] = outcomes["ai_wealth_pp"]

    # Check the same six-quarter lag on the effective portfolio difference.
    calibration = json.loads((DATA / "wealth_calibration.json").read_text())["center"]
    for scope in ("ai", "all"):
        np.testing.assert_allclose(data[f"wealth_{scope}_pce_domestic_saar_bn"],
                                   calibration["domestic"] * data[f"wealth_{scope}_pce_real_saar_bn"], atol=1e-10)
    verify_wealth = wealth.loc["2021Q4":LAST, "wealth_ai_stock_real_bn"]
    pce_from_state = calibration["mpc"] * np.convolve(verify_wealth, calibration["weights"])[:len(verify_wealth)]
    np.testing.assert_allclose(data["wealth_ai_pce_real_saar_bn"], pce_from_state[1:], atol=1e-9)
    assert data["sp500_price_index"].loc[HISTORICAL].notna().all()
    assert data["sp500_price_index"].loc[NOWCAST+1:].isna().all()
    required = ["ai_basket_price_index", "wealth_ai_effective_real_bn", "wealth_ai_pce_real_saar_bn",
                "wealth_ai_pce_domestic_saar_bn", "wealth_ai_gdp_growth_pp"]
    assert data[required].notna().all().all()
    assert data.at[BEGIN, "sp500_price_index"] == data.at[BEGIN, "ai_basket_price_index"] == 100.
    assert data.at[NOWCAST, "market_close_date"] == CUTOFF
    assert np.isclose(data.at[NOWCAST, "sp500_close_price"], 7297.07, atol=.001)
    destination = DATA / "ai_wealth_history_charts.csv"
    data.to_csv(destination)
    saved = read(destination).set_index("quarter")
    np.testing.assert_array_equal(saved["wealth_ai_gdp_growth_pp"], outcomes["ai_wealth_pp"])
    np.testing.assert_array_equal(saved["wealth_ai_pce_real_saar_bn"], data["wealth_ai_pce_real_saar_bn"])
    print("32 continuous quarters; 160 firm-quarter prices and point-in-time weights.")
    print("Q4 observed prices frozen December 4; unsupported S&P forecast entries blank.")
    print("Integrated forecast contribution and model PCE match every output exactly; six-quarter response reproduced.")
    print(data.loc[[BEGIN, LAST_ACTUAL, NOWCAST, LAST], ["sp500_price_index", *required]].round(6).to_string())


if __name__ == "__main__":
    main()
