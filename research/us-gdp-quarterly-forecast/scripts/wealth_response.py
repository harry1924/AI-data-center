"""Comparable historical stock/wealth pairs and signed full-model GDP responses."""
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import pandas as pd

from build_ai_wealth_paths import WCAL, spending
from forecast import aipaths, annualize, build, gdp_data, policies, wealth_history

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PRIOR = ROOT.parent / "ai-wealth-effect" / "data"
NOW = "2026Q4"
FIRST = "2027Q1"
LAST = "2029Q4"
GRID = tuple(range(-30, 31, 5))


def read(source, **kwargs):
    return pd.read_csv(source, encoding="utf-8-sig", float_precision="round_trip", **kwargs)


def base(source):
    frame = read(source)
    return frame.loc[frame["scenario"].eq("base")].set_index("quarter").sort_index()


def history_comparison(market):
    chart = read(DATA / "ai_wealth_history_charts.csv", index_col="quarter")
    decomp = base(DATA / "ai_decomposition.csv")
    weights = read(DATA / "ai_wealth_history_basket_weights.csv")
    opening_basket = weights.groupby("quarter")["resident_opening_holdings_nominal_bn"].sum()

    prior = read(PRIOR / "equity_inputs.csv")
    prior.index = pd.PeriodIndex(prior["date"], freq="Q").astype(str)
    opening_us = prior["us_eligible_opening_bn"]
    opening_foreign = prior["foreign_eligible_opening_bn"]
    opening_all = opening_us + opening_foreign
    market_value = opening_us * prior["return_VTI"] + opening_foreign * prior["return_ACWX"]
    update = read(DATA / "ai_wealth_market_update.csv", index_col="metric")["value"]
    market_value.at[NOW] = (opening_us.at[NOW] * update["q4_to_cutoff_US_stock_return"]
                             + opening_foreign.at[NOW] * update["q4_to_cutoff_non_US_stock_return"])
    future_opening = market[["open_ai_basket_bn", "open_other_us_bn", "open_foreign_bn"]].sum(axis=1)
    opening_all = pd.concat([opening_all.loc[:NOW], future_opening])
    market_value = pd.concat([market_value.loc[:NOW], market["gain_listed_bn"]])
    opening_basket = pd.concat([opening_basket, market["open_ai_basket_bn"]])

    # Include 2021Q4 as an unplotted boundary for the first S&P quarter change.
    sp_prior = read(PRIOR / "raw/SP500.csv", index_col="observation_date")["SP500"]
    price = chart["sp500_close_price"].copy()
    price.at["2021Q4"] = sp_prior.at["2021-12-31"]
    sp_return = 100 * price.sort_index().pct_change(fill_method=None).reindex(chart.index)
    identity = chart[["status", "market_status", "wealth_status", "version"]].copy()
    identity.loc["2026Q3", "wealth_status"] = "equity_nowcast_estimate"
    rows = []
    for scope, market_label, opening, marked, attr, contribution in [
        ("ai_basket", "AI八家公司篮子", opening_basket,
         opening_basket * chart["ai_basket_price_return_pct"] / 100,
         "wealth_ai_valuation_nominal_bn", decomp["ai_wealth_pp"]),
        ("all_listed", "美国居民持有的上市股票组合", opening_all,
         market_value, "wealth_all_listed_valuation_nominal_bn", decomp["wealth_all_pp"]),
    ]:
        key = "ai" if scope == "ai_basket" else "all"
        table = identity.assign(scope=scope, price_scope_label=market_label)
        table["price_return_pct"] = 100 * marked / opening
        table["sp500_return_pct"] = sp_return
        table["resident_holdings_nominal_bn"] = opening
        table["price_mark_nominal_bn"] = marked
        table["valuation_gain_nominal_bn"] = chart[attr]
        table["pce_gross_real_saar_bn"] = chart[f"wealth_{key}_pce_real_saar_bn"]
        table["pce_domestic_real_saar_bn"] = chart[f"wealth_{key}_pce_domestic_saar_bn"]
        table["gdp_contribution_pp"] = contribution
        assert table.drop(columns="sp500_return_pct").notna().all().all()
        rows.append(table)
    output = pd.concat(rows)
    np.testing.assert_array_equal(rows[0]["gdp_contribution_pp"], chart["wealth_ai_gdp_growth_pp"])
    np.testing.assert_allclose(rows[0]["price_return_pct"], chart["ai_basket_price_return_pct"], atol=1e-12)
    np.testing.assert_allclose(rows[1].loc[NOW:, "price_mark_nominal_bn"],
                               rows[1].loc[NOW:, "valuation_gain_nominal_bn"], atol=1e-8)
    return output


def equity_inputs(wealth):
    # Frozen historical input provides 2010 warm-up. Current nowcast and the
    # forecast overwrite only their model-approved rows, without resetting state.
    pre = read(PRIOR / "model_inputs.csv")
    pre.index = pd.PeriodIndex(pre["date"], freq="Q")
    fields = ["gain_ai_bn", "gain_ai_bottom_bn", "gain_ai_top_bn", "gain_resident_listed_bn", "pce_price"]
    future = wealth[fields].copy()
    future.index = pd.PeriodIndex(future.index, freq="Q")
    history = pre.loc[:"2026Q3", fields]
    assumptions = pd.concat([history, future.loc[NOW:]])
    assert assumptions.index.is_unique and assumptions.index.is_monotonic_increasing
    return assumptions


def signed_response(market, frozen_wealth, scope="ai_basket"):
    histories = equity_inputs(frozen_wealth)
    paths = aipaths()
    policies_base = [row for row in policies() if row["scenario"] == "base"]
    rows, policy_paths, names = [], [], []
    groups, prefix = {
        "ai_basket": (("ai_basket",), "AI_stock"),
        "us_listed": (("ai_basket","other_us"), "us_listed_stock"),
        "all_listed": (("ai_basket","other_us","foreign"), "all_listed_stock"),
    }[scope]
    is_ai = scope == "ai_basket"
    is_us = scope == "us_listed"
    ai_end = market["end_ai_basket_bn"]
    other_end = {k: market[f"open_{k}_bn"] * (1 + market[f"price_{k}_return"])
                 for k in ("other_us", "foreign")}
    exposure = ai_end if is_ai else ai_end + sum(other_end[k] for k in groups if k != "ai_basket")
    opening = sum(market.at[FIRST, f"open_{k}_bn"] for k in groups)
    anchor_deflator = histories.at[pd.Period(FIRST), "pce_price"]

    for shock in GRID:
        name = f"{prefix}_{shock:+d}pct"
        names.append(name)
        scenario = histories.copy()
        marks = exposure * shock / 100
        ai_marks = ai_end * shock / 100
        for values, fields in ((ai_marks, ("gain_ai_bn", "gain_ai_bottom_bn", "gain_ai_top_bn")),
                               (marks, ("gain_resident_listed_bn",))):
            new_value = values.diff()
            new_value.iloc[0] = values.iloc[0]
            for field in fields:
                scenario.loc[FIRST:, field] += new_value.to_numpy()
        flows = spending(scenario, "center", "explicit")
        policy_paths.extend(dict(row, scenario=name) for row in policies_base)
        for q in pd.period_range(NOW, LAST, freq="Q"):
            label = str(q)
            state = flows.loc[q]
            before = frozen_wealth.loc[label]
            modeled = dict(paths[(label, "base")],
                           wealth_ai_saar_bn=float(state["wealth_ai_saar_bn"]),
                           wealth_all_saar_bn=float(state["wealth_all_saar_bn"]))
            paths[(label, name)] = modeled
            nominal_gap = 0. if label == NOW else marks.at[label]
            real_gap = nominal_gap / scenario.at[q, "pce_price"]
            np.testing.assert_allclose(state["wealth_ai_stock_real_bn"] - before["wealth_ai_stock_real_bn"], (0. if label == NOW else ai_marks.at[label]) / scenario.at[q, "pce_price"], atol=1e-8)
            np.testing.assert_allclose(state["wealth_all_stock_real_bn"] - before["wealth_all_stock_real_bn"], real_gap, atol=1e-8)
            gross = state["wealth_all_saar_bn"] - before["wealth_all_saar_bn"]
            domestic = gross - (state["wealth_all_import_saar_bn"] - before["wealth_all_import_saar_bn"])
            if is_ai:
                np.testing.assert_allclose(gross, state["wealth_ai_saar_bn"] - before["wealth_ai_saar_bn"], atol=1e-9)
            np.testing.assert_allclose(domestic, gross * WCAL["center"]["domestic"], atol=1e-9)
            result = dict(quarter=label, scenario=name, scope=scope, price_shock_pct=shock,
                             opening_resident_holdings_nominal_bn=opening,
                             base_shock_quarter_end_holdings_nominal_bn=exposure.at[FIRST],
                             shock_wealth_change_nominal_bn=marks.at[FIRST],
                             shock_wealth_change_real_bn=marks.at[FIRST] / anchor_deflator,
                             current_wealth_change_nominal_bn=nominal_gap, current_wealth_change_real_bn=real_gap,
                             wealth_pce_gross_change_saar_bn=gross, wealth_pce_domestic_change_saar_bn=domestic,
                             wealth_pce_gross_change_this_quarter_bn=gross/4.,
                             wealth_pce_domestic_change_this_quarter_bn=domestic/4.)
            if is_us:
                ai_change = 0. if label == NOW else ai_marks.at[label]
                other_us_change = 0. if label == NOW else other_end["other_us"].at[label] * shock / 100
                foreign_end = market.at[FIRST, "open_foreign_bn"] if label == NOW else other_end["foreign"].at[label]
                np.testing.assert_allclose(ai_change + other_us_change, nominal_gap, atol=1e-9)
                result.update(
                    current_ai_wealth_change_nominal_bn=ai_change,
                    current_other_us_wealth_change_nominal_bn=other_us_change,
                    current_foreign_wealth_change_nominal_bn=0.,
                    foreign_end_holdings_nominal_bn=foreign_end,
                    foreign_price_ratio_vs_base=1.,
                    us_price_ratio_vs_base=1. if label == NOW else 1. + shock / 100,
                    wealth_pce_import_change_saar_bn=gross-domestic,
                )
            rows.append(result)
        if is_ai and shock == -20:
            for label in pd.period_range(NOW, LAST, freq="Q").astype(str):
                for field in ("wealth_ai_saar_bn", "wealth_all_saar_bn"):
                    np.testing.assert_allclose(paths[(label,name)][field], paths[(label,"W")][field], atol=1e-8)

    quarters, _, _, _, levels = build(gdp_data(),paths,wealth_history(),scenarios=tuple(names),
                                      policy_rows=policy_paths,forecast_only=True,save_inputs=False)
    qcols = ["quarter","scenario","status","gdp_qoq_saar_pct","gdp_level_bn"]
    active = pd.DataFrame(quarters)[qcols]
    output = pd.DataFrame(rows).merge(active,on=["quarter","scenario"],validate="one_to_one")
    initial = output.loc[output["quarter"].eq(NOW)]
    assert initial["gdp_level_bn"].nunique() == 1
    assert initial["wealth_pce_gross_change_saar_bn"].abs().max() < 1e-10
    q0 = output.loc[output["price_shock_pct"].eq(0)].set_index("quarter")
    for field,diff in (("gdp_qoq_saar_pct","gdp_growth_change_pp"),("gdp_level_bn","gdp_level_change_bn")):
        output[diff] = output[field] - output["quarter"].map(q0[field])

    annual = pd.DataFrame(annualize(levels)).query("year >= 2027")
    counterpart = annual.loc[annual["scenario"].eq(f"{prefix}_+0pct")].set_index("year")
    annual["gdp_growth_change_pp"] = annual["gdp_calendar_pct"] - annual["year"].map(counterpart["gdp_calendar_pct"])
    annual["gdp_level_change_bn"] = annual["gdp_level_bn"] - annual["year"].map(counterpart["gdp_level_bn"])
    flows = output.loc[output["quarter"].ge(FIRST)].copy()
    flows["year"] = flows["quarter"].str[:4].astype(int)
    annual_flows = flows.groupby(["year","scenario"])[["wealth_pce_gross_change_this_quarter_bn",
                                                       "wealth_pce_domestic_change_this_quarter_bn"]].sum()
    annual_flows.columns = ["wealth_pce_gross_change_bn","wealth_pce_domestic_change_bn"]
    metadata = ["scenario","scope","price_shock_pct","opening_resident_holdings_nominal_bn",
                "base_shock_quarter_end_holdings_nominal_bn","shock_wealth_change_nominal_bn","shock_wealth_change_real_bn"]
    scenario_metadata = output[metadata].drop_duplicates()
    result = annual.merge(annual_flows,on=["year","scenario"],validate="one_to_one")
    result = result.merge(scenario_metadata,on="scenario",validate="many_to_one")
    result = result.sort_values(["year","price_shock_pct"])
    if is_us:
        result["wealth_pce_import_change_bn"] = result["wealth_pce_gross_change_bn"] - result["wealth_pce_domestic_change_bn"]
        zero = result["price_shock_pct"].eq(0)
        for field in ("gdp_level_change_bn", "gdp_growth_change_pp", "wealth_pce_gross_change_bn",
                      "wealth_pce_domestic_change_bn", "wealth_pce_import_change_bn"):
            np.testing.assert_allclose(result.loc[zero, field], 0., atol=1e-9)
        for field in ("shock_wealth_change_nominal_bn", "wealth_pce_gross_change_bn",
                      "wealth_pce_domestic_change_bn", "wealth_pce_import_change_bn"):
            np.testing.assert_array_equal(np.sign(result[field]), np.sign(result["price_shock_pct"]))
        assert output.groupby("quarter")["foreign_end_holdings_nominal_bn"].nunique().eq(1).all()
        assert output["current_foreign_wealth_change_nominal_bn"].eq(0.).all()

    reference = read(DATA / "ai_shock_annual.csv")
    for shock, label in ([(0,"B"),(-20,"W")] if is_ai else [(0,"B")]):
        check = result.query("price_shock_pct == @shock")
        expected = reference.query("scenario == @label and year >= 2027")
        for k in ("gdp_calendar_pct","gdp_level_bn"):
            np.testing.assert_allclose(check[k],expected[k],atol=1e-8,rtol=0.)
    assert output.groupby("price_shock_pct").size().eq(13).all()
    assert result.groupby("year").size().eq(len(GRID)).all()
    for rate in (10,20,30):
        plus = result.loc[result["price_shock_pct"].eq(rate)]
        minus = result.loc[result["price_shock_pct"].eq(-rate)]
        assert (plus["gdp_growth_change_pp"].iloc[:2] > 0).all()
        assert (minus["gdp_growth_change_pp"].iloc[:2] < 0).all()
        assert np.max(abs(plus["gdp_growth_change_pp"].to_numpy()+minus["gdp_growth_change_pp"].to_numpy()))>1e-8
    return result,output


def publish_us_listed(market, frozen):
    response, quarters = signed_response(market, frozen, "us_listed")
    response.to_csv(DATA / "wealth_response_us_listed_annual.csv", index=False)
    quarters.to_csv(DATA / "wealth_response_us_listed_quarterly.csv", index=False)
    print("US-listed-only: 13 full-model paths; foreign holdings fixed at each baseline level.")
    print("Zero shock matches B; resident nominal and real wealth, annual PCE, imports, reactions verified.")
    print(response.query("year in [2027, 2028] and price_shock_pct in [-20,-10,10,20]")[
        ["year","price_shock_pct","shock_wealth_change_nominal_bn","wealth_pce_gross_change_bn",
         "wealth_pce_domestic_change_bn"]].round(8).to_string(index=False))


def main():
    cli = ArgumentParser()
    cli.add_argument("--us-listed-only", action="store_true",
                     help="Re-run the 13 US-listed-only paths without writing any existing CSV.")
    args = cli.parse_args()
    base_market = base(DATA / "ai_wealth_market_scenarios.csv")
    frozen = base(DATA / "ai_wealth_paths.csv")
    if args.us_listed_only:
        publish_us_listed(base_market, frozen)
        return
    comparisons = history_comparison(base_market)
    runs = [signed_response(base_market, frozen, scope) for scope in ("ai_basket", "all_listed")]
    response = pd.concat([run[0] for run in runs], ignore_index=True)
    quarter_response = pd.concat([run[1] for run in runs], ignore_index=True)
    published = response.query("scope == 'all_listed' and year in [2027, 2028] and price_shock_pct in [10, 20]")
    np.testing.assert_allclose(published.gdp_growth_change_pp,
                               [.068285,.136570,.103146,.206146], atol=5e-7, rtol=0)

    comparisons.to_csv(DATA / "wealth_history_comparison.csv")
    response.to_csv(DATA / "wealth_response_annual.csv",index=False)
    quarter_response.to_csv(DATA / "wealth_response_quarterly.csv",index=False)
    print("Two comparable 32-quarter history scopes and 26 separately re-run signed shock paths.")
    print("Zero shock and -20% shock reproduce existing B/W full model levels and growth.")
    print(response.query("price_shock_pct in [-30,10,20,30]")[
        ["scope","year","price_shock_pct","shock_wealth_change_nominal_bn","wealth_pce_gross_change_bn",
         "wealth_pce_domestic_change_bn","gdp_growth_change_pp","gdp_level_change_bn"]].round(8).to_string(index=False))

    publish_us_listed(base_market, frozen)


if __name__ == "__main__":
    main()
