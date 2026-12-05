"""Domestic AI capital formation and stock wealth inputs for the expenditure model."""
from pathlib import Path
import json
import re

import numpy as np
import pandas as pd
from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw" / "ai_wealth"
CAPEX = ROOT.parent / "ai-capex-us-impact"
WEALTH = ROOT.parent / "ai-wealth-effect"
ASSUMPTIONS = json.loads((DATA / "ai_wealth_assumptions.json").read_text())
IO = json.loads((CAPEX / "data/parameters/core.json").read_text())
WCAL = json.loads((DATA / "wealth_calibration.json").read_text())
ACTUAL = pd.Period("2026Q3", freq="Q")
NOW = ACTUAL + 1
FUTURE = pd.period_range("2027Q1", "2029Q4", freq="Q")
CAPITAL = ("equipment", "structures", "ipp")


def quarter_csv(path, column):
    data = pd.read_csv(path, encoding="utf-8-sig")
    data.index = pd.PeriodIndex(data[column], freq="Q")
    return data


def census_structure():
    sheet = load_workbook(RAW / "census_privsatime.xlsx", read_only=True, data_only=True).active
    header = next(sheet.iter_rows(min_row=4, max_row=4, values_only=True))
    column = header.index("Data center")
    dates, values = [], []
    for record in sheet.iter_rows(min_row=5, values_only=True):
        if isinstance(record[column], (int, float)) and re.fullmatch(r"[A-Z][a-z]{2}-[0-9]{2}[rp]?", str(record[0])):
            dates.append(pd.to_datetime(record[0][:6], format="%b-%y"))
            values.append(record[column] / 1000)
    monthly = pd.Series(values, index=pd.DatetimeIndex(dates), name="census_dc_nominal_saar_bn").sort_index()
    monthly.index.name = "month"
    monthly.to_csv(DATA / "census_dc_structure_series.csv")
    assert np.isclose(monthly.loc["2026-10"].item(), 105.186)
    q = monthly.groupby(monthly.index.to_period("Q")).mean()
    incr = ASSUMPTIONS["by_q4_nominal_construction_monthly_growth"]
    q.at[NOW] = q.at[NOW] * (1 + (1 + incr) + (1 + incr)**2) / 3
    return q


def equipment_history(census_q, specification):
    """Common actual-equipment measurement prior to the GDP nowcast."""
    observed_real = quarter_csv(RAW / "B935RX1Q020SBEA.csv", "observation_date")["B935RX1Q020SBEA"].loc[:ACTUAL]
    observed_nom = quarter_csv(RAW / "B935RC1Q027SBEA.csv", "observation_date")["B935RC1Q027SBEA"].loc[:ACTUAL]
    fit_start, fit_end = ASSUMPTIONS["equipment_history_trends"][specification]
    time = pd.Series(np.arange(len(observed_real), dtype=float), index=observed_real.index)
    beta, intercept = np.polyfit(time.loc[fit_start:fit_end], np.log(observed_real.loc[fit_start:fit_end]), 1)
    baseline = np.exp(intercept+beta*time)
    date0 = pd.Period("2021Q4", "Q")
    price0 = observed_nom.at[date0] / observed_real.at[date0]
    share0 = ASSUMPTIONS["historical_data_center_ai_share"]["2021"][3]
    equipment_fraction = ASSUMPTIONS["equipment_share_of_data_center_pipeline"]
    embedded_estimate = census_q.at[date0] * equipment_fraction/(1-equipment_fraction) * share0 / price0
    normal_share = embedded_estimate / baseline.at[date0]
    estimate = []
    for q in pd.period_range(date0, ACTUAL, freq="Q"):
        total = observed_real.at[q]
        normal = min(total, baseline.at[q])
        excess = max(0.,total-normal)
        share = ASSUMPTIONS["historical_data_center_ai_share"][str(q.year)][q.quarter-1]
        # Old AI equipment in the in-trend component and newly attributed
        # above-trend equipment occupy disjoint pieces of observed equipment.
        gross = normal_share * normal + share * excess
        assert 0. <= gross <= total
        estimate.append([q,total,observed_nom.at[q],baseline.at[q],normal_share,share,
                         normal_share*normal,excess,share*excess,gross,gross*observed_nom.at[q]/total])
    columns = ["quarter","nipa_real_computers_bn","nipa_nominal_computers_bn","counterfactual_trend_bn",
               "in_trend_ai_share","above_trend_ai_share","ai_in_trend_real_bn","all_above_trend_real_bn",
               "ai_above_trend_real_bn","ai_real_hardware_bn","ai_nominal_hardware_bn"]
    data = pd.DataFrame(estimate,columns=columns).set_index("quarter")
    pipeline = quarter_csv(CAPEX / "data/evidence/fed074_figure2_digitized.csv", "quarter")["inflow_1x_usd_bn_saar"]
    data["fed_us_all_dc_pipeline_bn"] = pipeline
    data["fed_comparable_ai_equipment_proxy_bn"] = (data["fed_us_all_dc_pipeline_bn"] *
        equipment_fraction * data["above_trend_ai_share"] * ASSUMPTIONS["historical_equipment_pipeline_completion_fraction"])
    data["realized_to_project_equipment_ratio"] = data["ai_nominal_hardware_bn"] / data["fed_comparable_ai_equipment_proxy_bn"]
    overlap_start, overlap_end = ASSUMPTIONS["equipment_pipeline_overlap_for_calibration"]
    bridge = data.loc[overlap_start:overlap_end,"realized_to_project_equipment_ratio"].median()
    assert 0.<bridge<2.
    data["used_for_scaler"] = (data.index >= pd.Period(overlap_start,"Q")) & (data.index <= pd.Period(overlap_end,"Q"))
    data["median_pipeline_calibration"] = bridge
    return data,bridge


def capex_path(scenario, census_q, equipment, bridge):

    pars = ASSUMPTIONS["scenario"][scenario]
    pipeline_input = quarter_csv(CAPEX / "data/evidence/fed074_figure2_digitized.csv", "quarter")
    historical_price = quarter_csv(RAW / "bea_price_detail.csv", "date")
    historical_start = pd.Period("2021Q4", freq="Q")
    prices = historical_price[[f"{a}_index" for a in CAPITAL]].copy() / 100
    prices.columns = CAPITAL
    last_prices = prices.loc[ACTUAL]
    prices.loc[NOW] = last_prices * (1 + pd.Series(ASSUMPTIONS["price_q4_growth"]))
    out = []
    previous_all_structure = np.nan
    previous_pipeline = np.nan
    previous_attributed_dc = np.nan
    equipment_fraction = ASSUMPTIONS["equipment_share_of_data_center_pipeline"]
    structure_fraction = 1 - equipment_fraction
    for q in pd.period_range(historical_start, FUTURE[-1], freq="Q"):
        if q <= NOW:
            attributed_share = ASSUMPTIONS["historical_data_center_ai_share"][str(q.year)][q.quarter - 1]
            all_structure = census_q.at[q]
            delivery = ASSUMPTIONS["historical_equipment_pipeline_completion_fraction"]
            pipeline = pipeline_input["inflow_1x_usd_bn_saar"].get(q,np.nan)
            asset_status = "historic_nipa_census_estimate" if q <= ACTUAL else "bridged_project_nowcast"
        else:
            horizon = FUTURE.get_loc(q)
            next_prices = pd.Series({
                "equipment":pars["equipment_price_q"][horizon],
                "structures":pars["structures_price_q"], "ipp":pars["ipp_price_q"],
            })
            prices.loc[q] = last_prices * (1 + next_prices)
            if q.year <= 2027:
                pipeline = pipeline_input.at[q, pars["pipeline_series"]]
                attributed_share = pars["ai_share_2027"][q.quarter - 1]
                delivery = pars["delivery_2027"][q.quarter - 1]
            else:
                mature = pars["mature_pipeline_growth_q"]
                persistence = pars["pipeline_growth_persistence"]
                tail_growth = mature + persistence * (tail_growth - mature)
                pipeline = previous_pipeline * (1 + tail_growth)
            if q == pd.Period("2027Q4"):
                tail_growth = np.clip(pipeline / previous_pipeline - 1, -.06, .065)
            # New building projects convert at a slower pace than the headline equipment pipeline.
            adjust = ASSUMPTIONS["construction_adjustment_speed"]
            conditional_structure = (1 - adjust) * previous_all_structure + adjust * structure_fraction * pipeline * delivery
            cap = pars["construction_q_growth_cap"]
            all_structure = float(np.clip(conditional_structure, previous_all_structure * .92, previous_all_structure * (1 + cap)))
            asset_status = "forecast"
        last_prices = prices.loc[q]
        if q <= ACTUAL:
            equipment_nom = equipment.at[q,"ai_nominal_hardware_bn"]
        else:
            equipment_nom = equipment_fraction * pipeline * attributed_share * delivery * bridge
        premises_nom = all_structure * attributed_share
        dc_nom = equipment_nom + premises_nom
        offsite_early = ASSUMPTIONS["power_precedes_new_ai_load_fraction"]
        offsite_nom = ASSUMPTIONS["offsite_power_fraction_of_attributed_dc_equipment_and_premises"] * (
            (1 - offsite_early) * dc_nom + offsite_early * (previous_attributed_dc if np.isfinite(previous_attributed_dc) else dc_nom)
        )
        ipp_nom = ASSUMPTIONS["ipp_fraction_of_attributed_dc_equipment_and_premises"] * dc_nom
        eq = equipment_nom / last_prices["equipment"]
        premises = premises_nom / last_prices["structures"]
        power = offsite_nom / last_prices["structures"]
        ipp = ipp_nom / last_prices["ipp"]
        # Article's expenditure treatment uses direct plus indirect import incidence.
        # IO applies one gross-to-import bridge. Its separate VA estimate is not added.
        grouped = np.array([premises, eq, ipp, power])
        import_direct = grouped @ np.array(IO["io_direct_import"])
        import_intermediate = grouped @ np.array(IO["io_intermediate_import"])
        total_import = import_direct + import_intermediate
        nominal_total = equipment_nom + premises_nom + offsite_nom + ipp_nom
        out.append([q, asset_status, pipeline, attributed_share, delivery, all_structure,
                    equipment_nom, premises_nom, offsite_nom, ipp_nom, nominal_total,
                    last_prices["equipment"], last_prices["structures"], last_prices["ipp"],
                    eq, premises + power, ipp, power, grouped.sum(),
                    import_direct, import_intermediate, total_import])
        previous_all_structure = all_structure
        previous_attributed_dc = dc_nom
        previous_pipeline = pipeline
    columns = ["quarter","capex_status","pipeline_nominal_all_dc_saar_bn","ai_attribution_share",
               "equipment_pipeline_realization","census_or_forecast_all_structure_bn",
               "ai_equipment_nominal_bn","ai_dc_structure_nominal_bn","ai_offsite_power_nominal_bn",
               "ai_ipp_nominal_bn","ai_nominal_total_bn",
               "ai_equipment_deflator","ai_structures_deflator","ai_ipp_deflator",
               "ai_equipment_bn","ai_structures_bn","ai_ipp_bn","ai_offsite_power_bn","ai_gross_bn",
               "ai_import_direct_bn","ai_import_intermediate_bn","ai_import_bn"]
    return pd.DataFrame(out, columns=columns).set_index("quarter")


def market_update():
    quotes = pd.read_csv(RAW / "market_cutoff_20261204.csv").set_index("asset")
    old, new = quotes["2026-12-03"], quotes["2026-12-04"]
    day = new / old
    assert np.isclose(new["GSPC"], 7297.07, atol=.001)
    prior = quarter_csv(WEALTH / "data/equity_inputs.csv", "date").loc[NOW]
    old_prices = pd.read_csv(WEALTH / "data/raw/market_monthly_close.csv", index_col="date")
    np.testing.assert_allclose(old[old.index.intersection(old_prices.columns)],
                               old_prices.loc["2026-12-31", old.index.intersection(old_prices.columns)], atol=1e-5)
    factor = pd.read_csv(WEALTH / "data/ai_factor_coefficients.csv", index_col="ticker")
    firms = quarter_csv(WEALTH / "data/ai_attribution_firm_quarter.csv", "date").loc[NOW].set_index("ticker")
    daily_controls = np.array([np.log(day.RSP), (new.TNX-old.TNX)/100, np.log(day.VIX)])
    common_delta = np.exp(factor[["market","rates","volatility"]].to_numpy() @ daily_controls)
    common_delta = pd.Series(common_delta, index=factor.index)
    r_us = (1 + prior["return_VTI"]) * day.VTI - 1
    r_fx = (1 + prior["return_ACWX"]) * day.ACWX - 1
    us, fx = prior["us_eligible_opening_bn"], prior["foreign_eligible_opening_bn"]
    matched_gain = us * r_us + fx * r_fx
    residual_open = prior["initial_balance_bn"] - us - fx
    broad = matched_gain + residual_open * prior["excluded_market_beta"] * r_us
    common_before = prior["return_VTI"] - prior["gain_ai_top_bn"] / us
    top = us * (r_us - ((1 + common_before) * common_delta["VTI"] - 1))
    firm_rets = (1 + firms["price_return"]) * day.reindex(firms.index) - 1
    firm_common = (1 + firms["common_return"]) * common_delta.reindex(firms.index) - 1
    bottom = us * (firms["market_weight"] * firms["ai_exposure_part"] * (firm_rets - firm_common)).sum()
    # Update the same eight-company basket and underlying ordinary-stock holdings.
    group = us * firms["market_weight"].sum()
    group_end = group + us * (firms["market_weight"] * firm_rets).sum()
    start_levels = np.array([group_end, us * (1 + r_us) - group_end, fx * (1 + r_fx)])
    pure_ai_part = np.average(firms["ai_exposure_part"], weights=firms["market_weight"])
    update_history = {
        "gain_ai_bottom_bn": bottom, "gain_ai_top_bn": top,
        "gain_resident_listed_bn": matched_gain, "gain_all_bn": broad,
        "gain_ai_bn": (bottom + top) / 2,
    }
    check = pd.Series({**update_history, "opening_us_listed_bn":us, "opening_foreign_listed_bn":fx,
                       "q4_to_cutoff_US_stock_return":r_us, "q4_to_cutoff_non_US_stock_return":r_fx,
                       "ai_group_company_exposure_coefficient":pure_ai_part}, name="value")
    check.to_csv(DATA / "ai_wealth_market_update.csv", index_label="metric")
    return update_history, start_levels, pure_ai_part


def equity_paths(scenario, update, start_levels, pure_ai_part):
    pars = ASSUMPTIONS["scenario"]["base" if scenario == "W" else scenario]
    history = quarter_csv(WEALTH / "data/model_inputs.csv", "date").loc[:NOW].copy()
    for k, amount in update.items():
        history.at[NOW, k] = amount
    price = float(history.at[NOW, "pce_price"])
    columns = ["gain_ai_bn", "gain_resident_listed_bn", "gain_ai_bottom_bn", "gain_ai_top_bn", "pce_price"]
    history = history[columns]
    levels = start_levels.copy()
    future_out = []
    scenario_levels = []
    past_price_gap = 0.
    shock = WCAL["price_shock_W"]
    first_shock = pd.Period(shock["starts"], "Q")
    for k, q in enumerate(FUTURE):
        rates = np.array([pars["ai_price_return"][k], pars["us_other_price_return"][k], pars["foreign_price_return"][k]])
        total = levels @ rates
        attributed_top = levels[0] * (rates[0] - rates[1])
        attributed_bottom = attributed_top * pure_ai_part
        base_end = levels[0] * (1 + rates[0])
        level_multiplier = shock["ai_price_level_multiplier"] if scenario == "W" and q >= first_shock else 1.
        price_gap = base_end * (level_multiplier - 1.)
        new_mark = price_gap - past_price_gap
        # The W price shock is itself assigned to the AI basket. Enter the realized
        # counterfactual re-mark once in the AI slice and once in the all-stock total.
        # The two attribution columns are alternative paths for the same holdings.
        attributed_bottom += new_mark
        attributed_top += new_mark
        total += new_mark
        attributed = (attributed_bottom + attributed_top) / 2
        price *= 1 + pars["pce_price_q"]
        future_out.append([q,attributed,total,attributed_bottom,attributed_top,price])
        opening = [levels[0] + past_price_gap, *levels[1:]]
        ai_rate = (base_end + price_gap) / opening[0] - 1.
        scenario_levels.append([scenario,q,*opening,ai_rate,*rates[1:],attributed_bottom,attributed_top,total,
                                base_end,base_end+price_gap,level_multiplier,price_gap,new_mark])
        past_price_gap = price_gap
        levels *= (1 + rates)
    added = pd.DataFrame(future_out, columns=["quarter",*columns]).set_index("quarter")
    return pd.concat([history, added]), scenario_levels


def spending(path, calibration, kind, attribution=None):
    s = WCAL[calibration]
    alpha = s["bottom_weight"]
    if attribution == "bottom":
        alpha = 1.
    if attribution == "top":
        alpha = 0.
    # For 2010-2021 the published PR supplies a warm-start rule instead of raw firm proxies.
    attribution_gain = alpha * path["gain_ai_bottom_bn"] + (1 - alpha) * path["gain_ai_top_bn"]
    attribution_gain = attribution_gain.where(path.index >= pd.Period("2022Q1","Q"), 0.)
    gain = pd.DataFrame({
        "ai": attribution_gain.to_numpy(), "all": path["gain_resident_listed_bn"].to_numpy()
    }, index=path.index)
    p = np.zeros(2)
    t = np.zeros(2)
    state = []
    for q, newly in gain.iterrows():
        if q <= NOW or kind == "legacy":
            p += s["permanence"] * newly.to_numpy()
            t = s["decay"] * t + (1 - s["permanence"]) * newly.to_numpy()
        else:
            # Asset price scenario already specifies the persistent marked value.
            # Holding the last transient carry fixed leaves a price-reversal replication exact.
            p += newly.to_numpy()
        state.append((p + t) / path.at[q,"pce_price"])
    state = np.vstack(state)
    weights = np.asarray(s["weights"])
    assert np.isclose(weights.sum(),1.)
    out = pd.DataFrame({
        "wealth_ai_saar_bn": s["mpc"] * np.convolve(state[:,0], weights)[:len(state)],
        "wealth_all_saar_bn": s["mpc"] * np.convolve(state[:,1], weights)[:len(state)],
        "wealth_ai_stock_real_bn": state[:,0],
        "wealth_all_stock_real_bn": state[:,1],
    }, index=path.index)
    out["wealth_ai_import_saar_bn"] = (1-s["domestic"]) * out["wealth_ai_saar_bn"]
    out["wealth_all_import_saar_bn"] = (1-s["domestic"]) * out["wealth_all_saar_bn"]
    return out


def historical_wealth_support():
    """Shared calibration for the gross SAAR listed equity consumption adjustment."""
    history = quarter_csv(WEALTH / "data/model_inputs.csv", "date").loc[:ACTUAL]
    gross = spending(history, "center", "explicit")["wealth_all_saar_bn"]
    return {str(quarter): float(value) for quarter, value in gross.items()}


def contributions(frame, gdp):
    # Diagnostics only. Forecast model converts actual scenario level changes into
    # its internally-consistent additive contributions using price and GDP weights.
    divisor = gdp.reindex(frame.index).shift().ffill().fillna(gdp.at[ACTUAL])
    amount_to_pp = 400 / divisor
    frame["diagnostic_lag_gdp_bn"] = divisor
    frame["ai_investment_gross_pp"] = frame["ai_gross_bn"].diff() * amount_to_pp
    frame["ai_import_pp"] = -frame["ai_import_bn"].diff() * amount_to_pp
    frame["ai_direct_pp"] = frame["ai_investment_gross_pp"] + frame["ai_import_pp"]
    for species in ("ai","all"):
        level = frame[f"wealth_{species}_saar_bn"]
        imports = frame[f"wealth_{species}_import_saar_bn"]
        frame[f"wealth_{species}_gross_pp"] = level.diff() * amount_to_pp
        frame[f"wealth_{species}_pp"] = (level-imports).diff() * amount_to_pp
    return frame


def main():
    census = census_structure()
    equipment, bridge = equipment_history(census, "center")
    updated, start, pure_ai = market_update()
    gdp = quarter_csv(DATA / "raw/nipa_through_2026q3.csv", "quarter")["gdp_level_bn"]
    rows, sensitivities, nominal_levels = [], [], []
    for scenario in [*ASSUMPTIONS["scenario"], "W"]:
        investment = capex_path("base" if scenario == "W" else scenario, census, equipment, bridge)
        history, level_rows = equity_paths(scenario, updated, start, pure_ai)
        central = spending(history,"center","explicit")
        table = contributions(investment.join(central).join(history), gdp)
        table["scenario"] = scenario
        table["status"] = np.select([table.index < ACTUAL, table.index == ACTUAL, table.index == NOW],
                                    ["history_model_estimate","GDP_published_equity_nowcast","nowcast"],default="forecast")
        table.loc["2021Q4","status"] = "historic_anchor_without_growth"
        start_q = "2021Q4" if scenario == "base" else "2026Q3"
        rows.append(table.loc[start_q:])
        nominal_levels.extend(level_rows)
        alternatives = (
            ("center_explicit","center","explicit",None), ("center_legacy_decay","center","legacy",None),
            ("bottom_only","center","explicit","bottom"), ("top_only","center","explicit","top"),
            ("lower_mpc_slower","low","explicit",None), ("higher_mpc_AER","high","explicit",None),
        )
        for label, calibration, decay, route in alternatives:
            sensitivity = spending(history,calibration,decay,route).loc["2026Q3":].copy()
            sensitivity["specification"] = label
            sensitivity["scenario"] = scenario
            sensitivity["domestic_share"] = WCAL[calibration]["domestic"]
            sensitivities.append(sensitivity)
    frame = pd.concat(rows).rename_axis("quarter").reset_index()
    primary = ["quarter","scenario","ai_direct_pp","ai_investment_gross_pp","ai_import_pp",
               "wealth_ai_gross_pp","wealth_all_gross_pp","wealth_ai_pp","wealth_all_pp",
               "wealth_ai_saar_bn","wealth_all_saar_bn","ai_equipment_bn","ai_structures_bn",
               "ai_ipp_bn","ai_import_bn"]
    frame = frame[primary + [c for c in frame.columns if c not in primary]]
    assert not frame.loc[frame.quarter.ne(pd.Period("2021Q4","Q")), primary].isna().any().any()
    anchor = frame.loc[frame.quarter.eq(pd.Period("2021Q4","Q"))]
    assert not anchor[[c for c in primary if c.endswith("_bn")]].isna().any().any()
    assert (frame["ai_import_bn"] <= frame["ai_gross_bn"]).all()
    np.testing.assert_allclose(frame["ai_investment_gross_pp"] + frame["ai_import_pp"], frame["ai_direct_pp"], equal_nan=True)
    for q in (ACTUAL,NOW):
        sample = frame.loc[frame.quarter.eq(q),primary[2:]].to_numpy()
        np.testing.assert_allclose(sample, np.repeat(sample[:1],len(sample),axis=0))
    released = quarter_csv(WEALTH / "data/quarterly.csv","date").loc["2022Q1":"2026Q3"]
    computed = frame.set_index("quarter").loc[lambda s:s.scenario.eq("base")].loc["2022Q1":"2026Q3"]
    published_center = json.loads((WEALTH / "data/parameters.json").read_text())["center"]
    if WCAL["center"] == published_center:
        np.testing.assert_allclose(computed["wealth_ai_saar_bn"],released["pce_ai_saar_bn"],atol=1e-9)
        np.testing.assert_allclose(computed["wealth_all_saar_bn"],released["pce_all_saar_bn"],atol=1e-9)
    the_history = pd.Series(historical_wealth_support())
    np.testing.assert_allclose(computed["wealth_all_saar_bn"], the_history.loc[computed.index.astype(str)], atol=1e-9)
    frame.to_csv(DATA/"ai_wealth_paths.csv",index=False)
    prior = quarter_csv(RAW / "review_prior_capex_proxy_3e9796c.csv","quarter").drop(columns="quarter").add_prefix("prior_")
    revised = frame.loc[frame.scenario.eq("base")].set_index("quarter")
    cols = ["capex_status","ai_gross_bn","ai_nominal_total_bn","ai_import_bn","ai_equipment_nominal_bn","ai_direct_pp"]
    comparison = equipment.join(prior,how="outer").join(revised[cols],how="outer")
    comparison["source_revision_real_ai_gross_bn"] = comparison["ai_gross_bn"]-comparison["prior_ai_gross_bn"]
    comparison.rename_axis("quarter").to_csv(DATA/"ai_investment_historical_bridge.csv")
    alternatives = []
    for key in (*ASSUMPTIONS["equipment_history_trends"],"unscaled_project_pipeline"):
        alternative_name = "center" if key == "unscaled_project_pipeline" else key
        inputs, scaled = equipment_history(census,alternative_name)
        actual_scale = 1. if key == "unscaled_project_pipeline" else scaled
        sensitivity = capex_path("base",census,inputs,actual_scale)
        sensitivity["pipeline_calibration"] = actual_scale
        sensitivity["specification"] = key
        alternatives.append(sensitivity)
    pd.concat(alternatives).rename_axis("quarter").to_csv(DATA/"ai_investment_bridge_sensitivity.csv")
    pd.concat(sensitivities).rename_axis("quarter").to_csv(DATA/"ai_wealth_sensitivity.csv")
    headers = ["scenario","quarter","open_ai_basket_bn","open_other_us_bn","open_foreign_bn","price_ai_return",
               "price_other_us_return","price_foreign_return","gain_ai_bottom_bn","gain_ai_top_bn","gain_listed_bn",
               "end_no_W_ai_basket_bn","end_ai_basket_bn","ai_price_level_vs_no_W","ai_price_shock_gap_bn",
               "new_W_gain_bn"]
    marked = pd.DataFrame(nominal_levels,columns=headers)
    base = marked.query('scenario == "base"').set_index("quarter")
    stressed = marked.query('scenario == "W"').set_index("quarter")
    np.testing.assert_allclose(stressed["end_ai_basket_bn"] / base["end_ai_basket_bn"],
                               WCAL["price_shock_W"]["ai_price_level_multiplier"])
    np.testing.assert_allclose(stressed["price_ai_return"].iloc[1:], base["price_ai_return"].iloc[1:])
    np.testing.assert_allclose(stressed["open_other_us_bn"], base["open_other_us_bn"])
    np.testing.assert_allclose(stressed["open_foreign_bn"], base["open_foreign_bn"])
    np.testing.assert_allclose(stressed["gain_listed_bn"] - base["gain_listed_bn"], stressed["new_W_gain_bn"])
    marked.to_csv(DATA/"ai_wealth_market_scenarios.csv",index=False)
    print(f"Saved {len(frame)} rows. Non-overlap, scenario-anchor and previous wealth reproduction checks passed.")
    print(frame.loc[frame["quarter"].eq(NOW),primary].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
