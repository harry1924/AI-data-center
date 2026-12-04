"""Recompute harmonized literature quantities from explicitly cited published inputs.

Numerical chart readings reflect pixel/vector coordinates from the author sources.
No original Bloomberg or UHERO unpublished data, Atlanta regression data, or
county-level AER estimates are reconstructed from an endorsement or web summary.
"""
from pathlib import Path
import csv
import json
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "derived"
OUT.mkdir(exist_ok=True, parents=True)
PARAM = json.loads((ROOT / "data" / "parameters.json").read_text())

def write(name, rows):
    with (OUT / name).open("w", newline="") as stream:
        out = csv.DictWriter(stream, fieldnames=rows[0].keys())
        out.writeheader()
        out.writerows(rows)

gdp_source = ROOT / "data" / "literature" / "macro" / "GDPCA.csv"
gdp = pd.read_csv(gdp_source).assign(year=lambda x: x.observation_date.str[:4].astype(int)).set_index("year")["GDPCA"]
# Chart 2, native 1411 x 561. Zero and 3% ticks at y520.5 and y71.5.
chart_zero, chart_3ppt = 520.5, 71.5
scale = 3 / (chart_zero - chart_3ppt)
chart_rows = []
for year, wealth_y, total_y, gdp_y in [(2024, 494.5, 479.5, 101.5),
                                      (2025, 492.5, 447.5, 207.5),
                                      (2026, 489.5, 430.5, 192.5)]:
    wealth, total = [(chart_zero-y)*scale for y in (wealth_y, total_y)]
    chart_rows.append(dict(
        year=year, wealth_growth_pp=round(wealth, 3),
        investment_net_growth_pp=round(total-wealth, 3), combined_growth_pp=round(total, 3),
        real_gdp_growth_pct=round((chart_zero-gdp_y)*scale, 3),
        status="CIBC_2026_forecast" if year == 2026 else "published_estimate",
        source_vintage="2026-07-09",
        prior_year_GDP_current_vintage_real_bn=gdp.loc[year-1],
        implied_change_in_dva_support_real_bn=round(wealth/100*gdp.loc[year-1], 3),
        implied_change_wealth_exposure_trn_at_center_mpc_dva=round(
            wealth/100*gdp.loc[year-1]/(PARAM["center"]["mpc"]*PARAM["center"]["domestic"])/1000, 3),
    ))
write("cibc_chart2_reproduction.csv", chart_rows)

# UHERO published rounded level amounts imply ~12.74 trillion fully transmitted
# equity equivalent versus "just under $15trn" real accumulated gain. This is a
# backwards arithmetic audit, not recovery of the author's hidden wealth series.
uh_rows = []
for elasticity, use_level, trailing_head in [(0.02, 255, 0.4), (0.04, 509, 0.8)]:
    uh_rows.append(dict(
        annual_mpc_cents=elasticity*100,
        published_equity_wealth_nominal_trn=19.5,
        total_wealth_gain_nominal_trn=28.0,
        implied_ai_share_pct=100*19.5/28,
        published_pce_level_support_real_2017_bn_saar=use_level,
        approximate_rise_in_total_pce_real_2017_bn_saar=1500,
        reconstructed_pct_of_pce_rise=100*use_level/1500,
        implied_effective_equity_base_real_2017_trn=use_level/elasticity/1000,
        printed_2026q2_trailing4_gdp_contribution_pp=trailing_head,
        trailing4_gdp_contribution_if_apply_center_DVA_pp=trailing_head*PARAM["center"]["domestic"],
        trailing4_gdp_contribution_if_DVA_and_common_center_MPC_only_pp=(
            trailing_head*PARAM["center"]["domestic"]*PARAM["center"]["mpc"]/elasticity
        ),
        timing_note="UHERO four-quarter full-adjustment assumption; exact weights and series not published",
    ))
write("uhero_comparison_reproduction.csv", uh_rows)

# ING consultative arithmetic, based on broad financial assets rather than
# resident listed-stock price gains. 14 quarters between the 2022Q4 and 2026Q2 endpoints.
ing_financial_gain_bn, ing_mpc, ing_interval_quarters = 33_000.0, .015, 14
ing_arithmetic = ing_financial_gain_bn * ing_mpc
write("ing_arithmetic_reproduction.csv", [dict(
    published_gdp_scale_pct=.44,
    financial_asset_increase_nominal_bn=ing_financial_gain_bn,
    assumed_mpc=ing_mpc,  interval_quarters=ing_interval_quarters,
    arithmetic_pce_sum_nominal_bn=ing_arithmetic,
    mean_quarter_pce_nominal_bn=ing_arithmetic/ing_interval_quarters,
    mean_pce_nominal_bn_saar=4*ing_arithmetic/ing_interval_quarters,
    classification="broad financial asset proxy; GDP level scale, not a quarterly or annual growth attribution",
)])

# FEDS accessible Table Figure 5A estimates and standard errors in cents.
fed_beta, fed_se = 1.18, 0.23
fed_top, fed_other = 0.008, 0.075   # all-wealth income groups, Table 2
top, other = 42.063, 7.501          # prior CAPEX core.json USD trillions
top_weight = top/(top+other)
ratio = .027/.012                  # prior researcher calibration, not pooled study ratio
center = PARAM["center"]["mpc"]
fed_harmonized = [
    dict(spec="FEDS Figure 5A equity", annual_MPC_cents=fed_beta, se_cents=fed_se,
         approximate_95_ci_low=fed_beta-1.96*fed_se, approximate_95_ci_high=fed_beta+1.96*fed_se),
    dict(spec="R1 2026Q2 implied stock-specific calibration", annual_MPC_cents=100*(top*0.012+other*0.027)/(top+other),
         se_cents="", approximate_95_ci_low="", approximate_95_ci_high=""),
    dict(spec="FEDS all-wealth group coefficients weighted by R1 stock shares (invalid as equity estimate)",
         annual_MPC_cents=100*(top*fed_top+other*fed_other)/(top+other),
         se_cents="", approximate_95_ci_low="", approximate_95_ci_high=""),
    dict(spec="center group sensitivity if top/bottom MPC ratio is inherited at same R1 equity share",
         annual_MPC_cents=100*center, se_cents="", approximate_95_ci_low="", approximate_95_ci_high=""),
]
write("fed_weighted_mpc_reproduction.csv", fed_harmonized)
write("group_mpc_recalibration.csv", [dict(
    old_top_equity_share=top_weight, old_lower_80_equity_share=1-top_weight,
    assumed_other_over_top_ratio=ratio, target_cents=100*center,
    proposed_top_cents=100*center/(top_weight+(1-top_weight)*ratio),
    proposed_other_cents=100*center/(top_weight+(1-top_weight)*ratio)*ratio,
)])

# AER Section III.A and Table 1 column 4/Table 5. Conditional standard errors
# use the scale transformation in equation (16), holding model quantities fixed.
write("aer_structural_mpc_reproduction.csv", [
    dict(estimator="Section III.A / Equation 16 / Table 1 column 4",
         mpc=3.23/(1.5*(2/3)), fixed_multiplier=1.5, fixed_labor_share=2/3,
         conditional_se_cents=1.01*(3.23/3.24), horizon="Annual flow at approx. two years"),
    dict(estimator="Table 5 state consumption C1 / Equation 18",
         mpc=4.82/1.5, fixed_multiplier=1.5, fixed_labor_share="not in eq18",
         conditional_se_cents=1.97/1.5, horizon="Annual state PCE; same calibration cross-check"),
    dict(estimator="Section III.A alternative calibration",
         mpc=3.23/(1.33*0.6), fixed_multiplier=1.33, fixed_labor_share=.6,
         conditional_se_cents=1.01*(3.23/3.24)/(1.33*.6), horizon="Same response horizon; assumed model quantities vary"),
])
# Published Figure 2B nontradable payroll PDF vector, page 1628, actual h=-1 and h=7 endpoints.
# A monotone envelope of normalized payroll response offers a high timing proxy.
raw_y = [325.2216,313.6162,296.3027,298.4785,283.6258,276.6158,284.9278,274.1563,274.1503]
normalized = np.array([(raw_y[0] - y)/(raw_y[0] - raw_y[-1]) for y in raw_y[1:]])
envelope = np.maximum.accumulate(normalized)
envelope[-1] = 1
rounded = np.diff(np.r_[0, np.round(envelope, 3)])
assert np.isclose(rounded.sum(), 1)
write("aer_figure2_transmission_proxy.csv", [
    dict(quarters_from_shock=h, normalized_published_payroll=normalized[h],
         monotone_payroll_proxy=envelope[h], mpc_kernel_derived=rounded[h],
         mpc_kernel_project_assumption=(PARAM["high"]["weights"][h] if h < len(PARAM["high"]["weights"]) else np.nan))
    for h in range(8)
])

# Atlanta pp. 15–20 gives rounded group wealth shares and equity weights
# (figure 4 text) and reports household wealth 9.3x annual consumption (figure 5).
groups = list(zip(
    ["top_1", "wealth_90_99", "wealth_50_90", "bottom_50"],
    [.29,.35,.31,.05], [.50,.31,.11,.06], [.0275,.0275,.0525,.23],
))
agg_stock_weight = sum(wealth*equity for _,wealth,equity,_ in groups)
agg_spending_weight = sum(wealth*equity*mpc for _,wealth,equity,mpc in groups)
write("atlanta_equity_weights_reproduction.csv", [
    dict(group=group, wealth_share=wealth, equity_share_of_wealth=equity,
         normalized_share_stock_exposure=wealth*equity/agg_stock_weight, Swedish_group_annual_mpc=mpc,
         group_consumption_sensitivity_to_market=wealth*equity*mpc*9.3)
    for group,wealth,equity,mpc in groups
] + [dict(group="total",
          wealth_share=1, equity_share_of_wealth=agg_stock_weight,
          normalized_share_stock_exposure=1, Swedish_group_annual_mpc=agg_spending_weight/agg_stock_weight,
          group_consumption_sensitivity_to_market=agg_spending_weight*9.3)])
atlanta_rows = []
for pi, published in [(.025, [-3.00,-3.86,-5.14]),(.035,[-2.97,-3.82,-5.09])]:
    for r, effect in zip([-.25,-.35,-.50], published):
        real_return_shock = (r-.1003)/(1+pi)
        approx = 100*real_return_shock*9.3*agg_spending_weight
        atlanta_rows.append(dict(
            nominal_market_return_percent=100*r, inflation_percent=pi*100,
            baseline_nominal_market_return_percent=10.03,
            real_deviation_from_avg_market_return_percent=real_return_shock*100,
            published_real_consumption_growth_gap_pp=effect,
            rerun_using_rounded_source_weights_pp=approx, rounding_diff_pp=approx-effect,
            published_real_consumption_growth_pp=2.75+effect,
            GDP_growth_contribution_pp_if_apply_center_DVA_and_2025_PCE_weight=effect*PARAM["center"]["domestic"]*.68,
        ))
assert max(abs(row["rounding_diff_pp"]) for row in atlanta_rows) < .025
write("atlanta_table2_reproduction.csv", atlanta_rows)

# Compare stock-level shocks with fixed real USD $1000bn initial revaluation.
# $1tn originated once, and is simultaneously the first-period stock gap.
levels = {
    "permanent_gain":[1000]*12,
    "temporary_gain_reversed_at_q4":[1000]*3+[0]*9,
    "permanent_loss":[-1000]*12,
}
specs = [
    ("4q_holding_center", [0.25]*4,center),
    ("6q_project_center",PARAM["center"]["weights"],center),
    ("8q_same_mpc_delayed", PARAM["low"]["weights"],center),
    ("8q_AER_proxy_high", PARAM["high"]["weights"],PARAM["high"]["mpc"]),
]
steps = []
for spec, kernel, mpc in specs:
    assert np.isclose(sum(kernel),1)
    for shock, stock in levels.items():
        flows = np.convolve(stock, kernel)[:12] * mpc / 4
        for t, flow in enumerate(flows):
            steps.append(dict(
                specification=spec, wealth_case=shock, quarter_from_shock=t+1,
                wealth_gap_real_bn=stock[t], real_pce_flow_bn=flow, real_pce_saar_bn=flow*4,
                domestic_dva_real_bn=flow*PARAM["center"]["domestic"],
            ))
write("mpc_horizon_shape_comparison.csv", steps)
assert abs(fed_harmonized[1]["annual_MPC_cents"]-1.4270095230409171)<1e-10
print("CIBC plot, UHERO arithmetic, Fed accessible estimates, AER formulas & payroll timing and Atlanta Table 2 checks passed")
