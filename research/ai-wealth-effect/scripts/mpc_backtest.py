"""Check consumption dynamics against broad household-equity revaluations.

This is a conditional predictive exercise, not an instrument or causal design.
Run from any directory. The public FRED source entries and versions are in
data/literature/macro/README.md. Does not independently estimate AI attribution.
"""
from pathlib import Path
import numpy as np
import pandas as pd
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "literature" / "macro"
OUT = ROOT / "data" / "derived"
OUT.mkdir(parents=True, exist_ok=True)
series = {
    "PCECC96": "pce", "DPIC96": "dpi", "B087RC1Q027SBEA": "transfers",
    "DPCERD3Q086SBEA": "pce_price", "BOGZ1FR153064475Q": "equity_reval",
    "BOGZ1FR155035015Q": "house_reval", "GS10": "ten_year",
    "FEDFUNDS": "funds_rate",
}
KERNELS = {
    "fast_4": [0.25] * 4,
    "center_6": [0.08, 0.13, 0.18, 0.22, 0.22, 0.17],
    "delayed_8": [0.05, 0.08, 0.10, 0.12, 0.15, 0.16, 0.17, 0.17],
    "AER_payroll_proxy_8": [0.227, 0.339, 0.0, 0.249, 0.137, 0.0, 0.048, 0.0],
}
BASE = ["lag_dC", "dDIexT", "dTransfers", "house_reval_4", "d10y", "dFF"]

def series_at_quarter(source):
    raw = pd.read_csv(RAW / f"{source}.csv")
    date = pd.to_datetime(raw.observation_date).dt.to_period("Q")
    values = pd.to_numeric(raw[source], errors="coerce")
    return values.groupby(date).mean().rename(series[source])

q = pd.concat([series_at_quarter(source) for source in series], axis=1)
price = q.pce_price / 100
q["transfers_real"] = q.transfers / price
q["income_ex_transfers"] = q.dpi - q.transfers_real
prior_consumption = q.pce.shift()
q["dC"] = q.pce.diff() / prior_consumption
q["lag_dC"] = q.dC.shift()
q["dDIexT"] = q.income_ex_transfers.diff() / prior_consumption
q["dTransfers"] = q.transfers_real.diff() / prior_consumption
q["d10y"] = q.ten_year.diff() / 100
q["dFF"] = q.funds_rate.diff() / 100
wealth = q.equity_reval / 1000 / price
houses = q.house_reval / 1000 / price
q["house_reval_4"] = sum(houses.shift(i)/4 for i in range(4)) / prior_consumption

for spec, kernel in KERNELS.items():
    def with_lags(x):
        return sum(weight * x.shift(lag) for lag, weight in enumerate(kernel)) / prior_consumption
    q[spec] = with_lags(wealth)
    q[f"{spec}_gain"] = with_lags(wealth.clip(lower=0))
    q[f"{spec}_loss"] = with_lags(wealth.clip(upper=0))

def design(frame, regressors):
    return frame[regressors].assign(const=1.0)

def estimate(frame, regressors):
    used = frame.dropna(subset=["dC", *regressors])
    design_matrix = design(used, regressors)
    x = design_matrix.to_numpy()
    y = used.dC.to_numpy()
    n, k = x.shape
    coefficient, *_ = np.linalg.lstsq(x, y, rcond=None)
    residual = y - x @ coefficient
    score = x * residual[:, None]
    covariance_middle = score.T @ score
    for lag in range(1, 7):
        previous = used.index.get_indexer(used.index - lag)
        matching = previous >= 0
        cross = score[matching].T @ score[previous[matching]]
        covariance_middle += (1 - lag / 7) * (cross + cross.T)
    bread = np.linalg.inv(x.T @ x)
    covariance = (bread @ covariance_middle @ bread) * n/(n-k)
    r2_adjusted = 1 - (residual@residual/(n-k))/(np.var(y, ddof=1))
    parameters = pd.Series(coefficient, index=design_matrix.columns)
    return SimpleNamespace(
        params=parameters, bse=pd.Series(np.sqrt(np.diag(covariance)), index=parameters.index),
        cov_params=lambda: pd.DataFrame(covariance), nobs=n, rsquared_adj=r2_adjusted,
        predict=lambda target: target @ parameters,
    )

def rows_for_mpc(fit, names, span, spec):
    for exposure in names:
        coeff = fit.params[exposure]
        se = fit.bse[exposure]
        persist = fit.params["lag_dC"]
        # Propagated eventual response after lagged real-PCE growth is stable.
        impact = coeff / (1 - persist)
        gradient = np.zeros(len(fit.params))
        gradient[fit.params.index.get_loc(exposure)] = 1 / (1 - persist)
        gradient[fit.params.index.get_loc("lag_dC")] = coeff / (1 - persist)**2
        impact_se = np.sqrt(gradient @ fit.cov_params().to_numpy() @ gradient)
        yield dict(
            sample=span, specification=spec, variable=exposure, quarters=int(fit.nobs),
            coefficient_cents=100*coeff, HAC_se_cents=100*se,
            cumulative_cents=100*impact, cumulative_delta_method_se_cents=100*impact_se,
            cumulative_ci95_lo_cents=100*(impact-1.96*impact_se),
            cumulative_ci95_hi_cents=100*(impact+1.96*impact_se), adjusted_r2=fit.rsquared_adj,
        )

estimates = []
for start, end, covid in [
    ("1990Q1", "2019Q4", False), ("1990Q1", "2026Q2", False), ("1990Q1", "2026Q2", True),
    ("2009Q3", "2026Q2", True), ("1990Q1", "2008Q4", False),
]:
    frame = q.loc[start:end]
    if covid:
        frame = frame[~frame.index.isin(pd.period_range("2020Q1", "2021Q2", freq="Q"))]
    sample = f"{start}-{end}" + (" exclude 2020Q1-2021Q2" if covid else "")
    for spec in KERNELS:
        fit = estimate(frame, BASE + [spec])
        estimates.extend(rows_for_mpc(fit, [spec], sample, "symmetric"))
    exposures = ["center_6_gain", "center_6_loss"]
    fit = estimate(frame, BASE + exposures)
    estimates.extend(rows_for_mpc(fit, exposures, sample, "gain_loss"))
pd.DataFrame(estimates).to_csv(OUT / "mpc_aggregate_regressions.csv", index=False)

windows = [
    ("dotcom unwind", "2000Q1", "2002Q4"),
    ("global financial crisis", "2007Q4", "2009Q2"),
    ("pre pandemic expansion", "2013Q1", "2019Q4"),
    ("2022 drawdown", "2022Q1", "2022Q4"),
    ("2023-26 rally", "2023Q1", "2026Q2"),
]
detail = []
scores = []
for label, start, end in windows:
    pre = q.loc[q.index < pd.Period(start, freq="Q")]
    pre = pre[~pre.index.isin(pd.period_range("2020Q1", "2021Q2", freq="Q"))]
    block = q.loc[start:end]
    all_regr = [*BASE, *KERNELS]
    pre = pre.dropna(subset=["dC", *all_regr])
    block = block.dropna(subset=["dC", *all_regr])
    for spec in ("excluded", *KERNELS):
        regressors = [*BASE, *([] if spec == "excluded" else [spec])]
        fit = estimate(pre, regressors)
        y = block.dC
        forecast = fit.predict(design(block, regressors))
        error = forecast - y
        scores.append(dict(
            event=label, train_through=str(pre.index[-1]), n_train=int(fit.nobs),
            evaluation_start=start, evaluation_end=end, scenario=spec, n_test=len(block),
            rmse_quarterly_percent=100*np.sqrt(np.mean(error**2)),
            mean_error_quarterly_pp=100*np.mean(error),
            predicted_stock_sign_quarter_sum_pct=(0 if spec == "excluded" else 100*(fit.params[spec]*block[spec]).sum()),
        ))
        for quarter in block.index:
            detail.append(dict(
                event=label, quarter=str(quarter), spec=spec,
                observed_pce_growth_pct=100*y.loc[quarter],
                predicted_pce_growth_pct=100*forecast.loc[quarter],
            ))
pd.DataFrame(scores).to_csv(OUT / "mpc_backtest_summary.csv", index=False)
pd.DataFrame(detail).to_csv(OUT / "mpc_backtest_quarters.csv", index=False)
assert np.isfinite(pd.DataFrame(estimates).cumulative_cents).all()
assert all(np.isclose(sum(k), 1) for k in KERNELS.values())
print("MPC backtests and HAC/delta-method estimates written")
