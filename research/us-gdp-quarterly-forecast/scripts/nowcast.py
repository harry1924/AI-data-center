"""Ragged-edge Q4-2026 expenditure bridge frozen on December 4 US Eastern Time."""
import calendar
from pathlib import Path
import json

import numpy as np
import pandas as pd
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "nowcast_raw"
PRODUCTION_HANDOFF = json.loads((ROOT / "data" / "parameters.json").read_text())["q1_overlap_weights"]
TARGET = pd.Period("2026Q4")
NOV = pd.Period("2026-11", "M")
OCT = NOV - 1
SEP = OCT - 1
START = pd.Period("2010Q1")
ACTUAL = TARGET - 1
RIDGE = 0.20  # shrink standardized coefs with n×0.20, exclude intercept from penalty
INV_MEDIAN_WEIGHT = 0.30
TRADE_REVERSION = 0.50  # share of the October goods gap surviving each missing month
TRADE_MONTHLY_TREND_CAP = 0.0025
TRADE_STICKY_EXPONENT = np.log(0.875) / np.log(TRADE_REVERSION)
CAPITAL_DELIVERY_SHARE = 0.40  # allocation sensitivity, not direct observation

BRIDGES = {
    "residential": ("real_private_residential_construction", "HOUST", "PERMIT"),
    "equipment": ("IPBUSEQ", "real_core_orders", "IPG334S"),
    "structures": ("real_private_nonres_construction",),
    "ipp": ("IPG334S", "real_labor_income_proxy"),
    "government": ("USGOVT", "real_public_construction"),
}
TARGET_LINES = {"gdp": 1, "goods": 3, "services": 14, "structures": 29,
                "equipment": 30, "ipp": 37, "residential": 41, "inventory_level": 42,
                "exports": 46, "x_goods": 47, "x_services": 48,
                "imports": 49, "m_goods": 50, "m_services": 51, "government": 52}


def read_alfred(name, group=""):
    df = pd.read_csv(RAW / group / f"{name}.csv")
    assert df.columns[1].endswith("_20261204"), name
    return pd.Series(df.iloc[:, 1].to_numpy(), index=pd.PeriodIndex(df.iloc[:, 0], freq="M"), name=name).dropna()


def nipa(path, freq, line_map):
    publication = json.loads((RAW / path).read_text())
    table = json.loads(json.loads(publication["Steps"][-1]["Prompts"][0]["PromtData"])["Table"])
    assert table["Description"].startswith("Last Revised on: November 25, 2026")
    rows = [[cell["CV"] for cell in r] for r in table["Data_Rows"]]
    months = {n.upper(): i for i, n in enumerate(calendar.month_abbr) if i}
    periods = [pd.Period(f"{year}{sub}" if freq == "Q" else f"{year}-{months[sub]:02d}", freq)
               for year, sub in zip(rows[0][2:], rows[1][2:])]
    by_line = {int(r[0]): r[2:] for r in rows[2:] if r[0].isdigit()}
    df = {}
    for name, line in line_map.items():
        obs = [float(n.replace(",", "")) if n not in ("", "...") else np.nan
               for n in by_line[line]]
        df[name] = pd.Series(obs, index=periods)
    return pd.DataFrame(df)


def growth(x, y):
    return 100 * ((x / y) ** 4 - 1)


def monthly_slice(q):
    return pd.period_range(q.asfreq("M", "start"), q.asfreq("M", "end"), freq="M")


def available_count(series):
    return int(series.reindex(monthly_slice(TARGET)).notna().sum())


def finish_quarter(series, q, count):
    """For absent months, extrapolate a robust lagged drift from the latest true month."""
    quarter = monthly_slice(q)
    origin = quarter[0] + count - 1
    history = series.loc[:origin]
    log_changes = np.log(history).diff().dropna()
    recent = log_changes.tail(6).median()
    normal = log_changes.tail(120).median()
    slope = 0.50 * recent + 0.50 * normal
    fills = series.reindex(quarter).astype(float).copy()
    for m in quarter[quarter > origin]:
        fills.loc[m] = history.loc[origin] * np.exp(slope * (m - origin).n)
    assert fills.notna().all() and history.index.max() == origin, (series.name, origin)
    prev = series.reindex(monthly_slice(q - 1)).mean()
    return fills, growth(fills.mean(), prev), slope


def ridge_predict(features, observed, current, weight, alpha=RIDGE):
    """Symmetric robust cap via historical 5/95th percentile and small ridge."""
    pct = features.quantile([0.05, 0.95])
    if len(features) < 20:
        raise ValueError("Insufficient pseudo-ragged bridge history")
    x = features.clip(lower=pct.iloc[0], upper=pct.iloc[1], axis="columns")
    xc = current.clip(lower=pct.iloc[0], upper=pct.iloc[1])
    sd = x.std().replace(0, 1)
    normalized = (x - x.mean()) / sd
    x_current = (xc - x.mean()) / sd
    z = np.column_stack([np.ones(len(x)), normalized.to_numpy()])
    valid = np.asarray(weight, float)
    penalty = np.diag([0] + [alpha * valid.sum()] * x.shape[1])
    beta = np.linalg.solve((z * valid[:, None]).T @ z + penalty, (z * valid[:, None]).T @ observed)
    fitted = z @ beta
    residual_sd = np.sqrt(np.average((observed - fitted) ** 2, weights=valid))
    pred = float(np.r_[1, x_current.to_numpy()] @ beta)
    return pred, residual_sd, dict(zip(["intercept", *features.columns], beta))


def target_feature_series(month, q, names, counts):
    inputs = {}
    for name, count in zip(names, counts):
        if month[name].reindex(monthly_slice(q)[:count]).isna().any():
            return None
        if month[name].reindex(monthly_slice(q - 1)).isna().any():
            return None
        inputs[name] = finish_quarter(month[name].dropna(), q, count)[1]
    return inputs


def fit_real_component(name, month, qdata, diagnostics, projected_months, validation):
    variables = BRIDGES[name]
    counts = [available_count(month[i]) for i in variables]
    idx = pd.period_range(START, TARGET, freq="Q")
    growths = growth(qdata[name], qdata[name].shift())
    rows = {}
    for q in idx:
        values = target_feature_series(month, q, variables, counts)
        if values is not None:
            rows[q] = {"lag_saar_pct": growths.get(q - 1), **values}
    x = pd.DataFrame.from_dict(rows, orient="index").astype(float)
    train = x.loc[:ACTUAL].join(growths.rename("y")).dropna()
    # Keep 2020–21 observations present as 1/4-weight sensitivity to mandated shutdowns.
    pandemic = train.index.isin(pd.period_range("2020Q1", "2021Q2", freq="Q"))
    w = np.where(pandemic, 0.25, 1.0)
    pred, sd, betas = ridge_predict(train.drop(columns="y"), train.y, x.loc[TARGET], w)
    holder = []
    for q, row in train.loc[pd.Period("2017Q1"):].iterrows():
        old = train.loc[:q-1]
        historical_pandemic = old.index.isin(pd.period_range("2020Q1", "2021Q2", freq="Q"))
        old_weight = np.where(historical_pandemic, 0.25, 1.0)
        forecast, _, _ = ridge_predict(old.drop(columns="y"), old.y, row.drop("y"), old_weight)
        holder.extend([
            (str(q), "bridge", forecast - row.y),
            (str(q), "12_quarter_median", old.y.tail(12).median() - row.y),
        ])
    errors = pd.DataFrame(holder, columns=["q", "method", "error"])
    for label, group in {
        "all": errors,
        "2020Q1-2021Q2": errors[errors.q.between("2020Q1", "2021Q2")],
        "other_quarters": errors[~errors.q.between("2020Q1", "2021Q2")],
    }.items():
        for method, sample in group.groupby("method"):
            validation.append({"component": name, "coverage": label, "method": method,
                               "n": len(sample), "mae_saar_pp": sample.error.abs().mean(),
                               "rmse_saar_pp": np.sqrt((sample.error ** 2).mean())})
    for series, count in zip(variables, counts):
        levels, scale, slope = finish_quarter(month[series].dropna(), TARGET, count)
        for k, v in levels.items():
            projected_months.append({"component": name, "series": series, "month": str(k),
                                     "value": v, "status": "observed" if k <= monthly_slice(TARGET)[count - 1] else "model",
                                     "series_qoq_saar_pct": scale, "missing_mom_trend_pct": 100 * np.expm1(slope)})
    for label, coeff in betas.items():
        diagnostics.append({"component": name, "term": label, "coef": coeff, "training_n": len(train),
                            "in_sample_rmse": sd, "current_input": x.loc[TARGET].get(label)})
    return pred


def trade_monthly(filename, column, labels, side):
    wb = load_workbook(RAW / filename, read_only=True, data_only=True)
    v = {}
    months = {n: i for i, n in enumerate(calendar.month_name) if i}
    year = 0
    current_side = "both" if side == "both" else "unset"
    for row in wb.active.values:
        if row[1] in labels:
            current_side = row[1]
        month = str(row[0]).split(" ")[0]
        if len(month) == 4 and month.isdigit():
            year = int(month)
        if month in months and isinstance(row[column], (int, float)) and current_side == side:
            period = pd.Period(f"{year}-{months[month]:02d}", "M")
            v[period] = row[column]
    wb.close()
    obs = pd.Series(v).sort_index()
    assert obs.index[-1] == SEP, (filename, side)
    return obs


def read_advance():
    frame = pd.read_csv(RAW / "advance_inputs.csv")
    assert max(frame.release_date_et) <= "2026-12-04"
    return frame.pivot(index="month", columns="series", values="value")


def goods_path(actual, october, persistence, periods=3, include_baseline=False):
    mean_q3 = actual.reindex(monthly_slice(ACTUAL)).mean()
    drift = np.log(actual).diff().tail(12).median()
    drift = float(np.clip(drift, -TRADE_MONTHLY_TREND_CAP, TRADE_MONTHLY_TREND_CAP))
    log_gap = np.log(october / mean_q3)
    idx = pd.period_range(OCT, periods=periods)
    baseline = pd.Series([mean_q3 * np.exp(step * drift) for step in range(periods)], index=idx)
    levels = baseline * np.exp(log_gap * np.power(persistence, np.arange(periods)))
    return (levels, mean_q3, baseline) if include_baseline else (levels, mean_q3)


def series_persistence(component, persistence):
    return persistence if component == "imports" else persistence ** TRADE_STICKY_EXPONENT


def trade(name, prefix, month, advance, projected_months, notes, sensitivity):
    side = "Exports" if prefix == "X" else "Imports"
    goods = trade_monthly("ft900_exhibit10.xlsx", 1, {"Exports", "Imports"}, side)
    services = trade_monthly("ft900_exhibit1.xlsx", 6 if prefix == "X" else 9, set(), "both") / month.PCEPI
    service_output, svc_growth, _ = finish_quarter(services.dropna(), TARGET, 0)
    n = f"Census_GOODS_{prefix}"
    price = advance.loc[str(OCT), f"BLS_GOODS_{prefix}_PRICE_MOM"] / 100
    oct_ratio = advance.loc[str(OCT), n] / advance.loc[str(SEP), n] / (1 + price)
    october = goods.loc[SEP] * oct_ratio
    persistence = series_persistence(name, TRADE_REVERSION)
    output, q3 = goods_path(goods, october, persistence)
    goods_growth = growth(output.mean(), q3)
    # Use the official FT900 latest nominal goods share to approximate chained aggregate.
    nominal_goods = trade_monthly("ft900_exhibit1.xlsx", 5 if prefix == "X" else 8, set(), "both")
    nominal_services = trade_monthly("ft900_exhibit1.xlsx", 6 if prefix == "X" else 9, set(), "both")
    goods_share = nominal_goods.reindex(monthly_slice(ACTUAL)).sum() / (nominal_goods + nominal_services).reindex(monthly_slice(ACTUAL)).sum()
    for series, values, gg in [("real_goods_trade", output, goods_growth), ("real_services_trade_proxy", service_output, svc_growth)]:
        for k, v in values.items():
            projected_months.append({"component": name, "series": series, "month": str(k),
                                     "value": v, "status": "deflated_advance" if k == OCT and series == "real_goods_trade" else "model",
                                     "series_qoq_saar_pct": gg, "missing_mom_trend_pct": None})
    def aggregate(goods_growth):
        return 100 * (((1 + goods_growth / 100) ** 0.25 * goods_share +
                       (1 + svc_growth / 100) ** 0.25 * (1 - goods_share)) ** 4 - 1)
    result = aggregate(goods_growth)
    for p in (0.0, 0.25, TRADE_REVERSION, 0.75, 1.0):
        effective = series_persistence(name, p)
        alternative = goods_path(goods, october, effective)[0]
        sensitivity.append({"component": name, "persistence": p, "effective_persistence": effective,
                            "growth_saar_pct": aggregate(growth(alternative.mean(), q3))})
    notes.append({"component": name, "q3_nominal_goods_weight": goods_share,
                  "goods_growth_saar_pct": goods_growth, "services_growth_saar_pct": svc_growth,
                  "oct_goods_deflated_mom_pct": 100 * (oct_ratio - 1), "aggregate_growth_saar_pct": result})
    return result


def capital_normal_path(capital, origin, method="carry50", periods=6):
    """Ex ante normal imports from only Q2/Q3, with robustness for exceptional momentum."""
    previous = capital.reindex(pd.period_range(origin-3, periods=3, freq="M")).mean()
    prior = capital.reindex(pd.period_range(origin-6, periods=3, freq="M")).mean()
    bounded_momentum = float(np.clip(np.log(previous/prior), -.06, .06))
    m = pd.period_range(origin, periods=periods, freq="M")
    drift = float(np.clip(np.log(capital.loc[:origin-1]).diff().tail(12).median(), -.0025, .0025))
    k = np.arange(periods)
    if method == "q3_flat":
        value = np.full(len(k), previous)
    elif method == "sep_drift":
        value = capital.loc[origin-1]*np.exp((k+1)*drift)
    else:
        coefficient = {"carry25": .25, "carry50": .50, "carry75": .75}[method]
        q4 = previous*np.exp(coefficient*bounded_momentum)
        # Match the quarter mean exactly while allowing a small prior month-to-month drift.
        base = np.exp(drift*(k%3))
        q1 = q4*np.exp(0.5*coefficient*bounded_momentum)
        value = np.where(k < 3, q4, q1) * base / np.exp(drift*np.arange(3)).mean()
    return pd.Series(value, index=m), previous


def capital_excursion(capital, origin, october_real, persistence, method="carry50", periods=6):
    normal, actual_q3 = capital_normal_path(capital, origin, method, periods)
    first_excess = np.log(october_real/normal.iloc[0])
    gross = normal*np.exp(first_excess*persistence**np.arange(periods))
    return gross, normal, actual_q3


def capital_absorption_row(capital, real_oct, p, share, prior_level, prior_trend, method="carry50"):
    effective = series_persistence("equipment", p)
    gross, normal, q3 = capital_excursion(capital, OCT, real_oct, effective, method, periods=3)
    total_delta = 12*(gross.mean()-q3)
    trend_delta = 12*(normal.mean()-q3)
    surprise = total_delta-trend_delta
    booked = share*surprise
    return dict(persistence=p, effective_persistence=effective, capital_delivery_share=share,
                normal_method=method, q3_capital_import_monthly_mil=q3,
                q4_projected_capital_import_monthly_mil=gross.mean(),
                q4_expected_capital_import_monthly_mil=normal.mean(),
                capital_goods_import_volume_delta_saar_mil=total_delta,
                capital_goods_normal_import_delta_saar_mil=trend_delta,
                capital_goods_surprise_import_delta_saar_mil=surprise,
                capital_goods_fixed_equipment_assumed_saar_mil=booked,
                capital_goods_surprise_unresolved_saar_mil=surprise-booked,
                capital_goods_identified_inventory_delta_saar_mil=None,
                capital_goods_identified_other_use_saar_mil=None,
                equipment_growth_saar_pct=growth(prior_level*prior_trend+booked, prior_level))


def equipment_delivery(pgrow, qdata, advance, sensitivity):
    capital = trade_monthly("ft900_exhibit10.xlsx", 4, {"Exports", "Imports"}, "Imports")
    factor = advance.loc[str(OCT), "Census_CAPITAL_GOODS_M"] / advance.loc[str(SEP), "Census_CAPITAL_GOODS_M"]
    price = advance.loc[str(OCT), "BLS_CAPITAL_GOODS_M_PRICE_MOM"] / 100
    real_oct = capital.loc[SEP] * factor / (1 + price)
    previous_equip = qdata.equipment.loc[ACTUAL]
    prior_trend = (1 + pgrow / 100) ** 0.25
    choose = lambda p, share, name="carry50": capital_absorption_row(capital, real_oct, p, share,
                                         previous_equip, prior_trend, name)
    center = choose(TRADE_REVERSION, CAPITAL_DELIVERY_SHARE)
    for p in (0.0, 0.25, TRADE_REVERSION, 0.75, 1.0):
        for share in (0.0, 0.20, CAPITAL_DELIVERY_SHARE, 0.60, 0.80):
            sensitivity.append(choose(p, share))
    legacy_path, q3 = goods_path(capital, real_oct, series_persistence("equipment", TRADE_REVERSION))
    old_gross_change = 12*(legacy_path.mean()-q3)
    center.update(equipment_proxy_pre_delivery_saar_pct=pgrow,
                  q3_relevant_capital_goods_import_monthly_mil=q3,
                  q4_relevant_capital_goods_import_monthly_mil=center["q4_projected_capital_import_monthly_mil"],
                  assumed_capital_import_current_quarter_delivery_share=CAPITAL_DELIVERY_SHARE,
                  legacy_q3_only_capital_import_delta_saar_mil=old_gross_change,
                  legacy_fixed_equipment_adjustment_saar_mil=CAPITAL_DELIVERY_SHARE*old_gross_change)
    assumptions = [choose(TRADE_REVERSION, CAPITAL_DELIVERY_SHARE, name)
                   for name in ("q3_flat","sep_drift","carry25","carry50","carry75")]
    return center["equipment_growth_saar_pct"], center, assumptions


def census_trade_history(filename, column):
    wb = load_workbook(RAW / "r4" / filename, read_only=True, data_only=True)
    n = {name: t for t, name in enumerate(calendar.month_name) if t}
    values = {}
    year = None
    for r in wb.active.values:
        key = str(r[0]).strip().split(" ")[0]
        if key.isdigit() and len(key) == 4:
            year = int(key)
        if key in n and isinstance(r[column], (int, float)):
            values[pd.Period(f"{year}-{n[key]:02d}", freq="M")] = float(r[column])
    wb.close()
    out = pd.Series(values).sort_index()
    assert out.index[0] == pd.Period("1994-01", "M") and out.index[-1] == SEP
    return out


def historical_goods_continuation(series, october, persistence):
    pre = series.loc[:october-1]
    base = pre.reindex(pd.period_range(october-3, periods=3, freq="M")).mean()
    drift = np.clip(np.log(pre).diff().tail(12).median(), -TRADE_MONTHLY_TREND_CAP, TRADE_MONTHLY_TREND_CAP)
    shocks = np.log(series.loc[october] / base) * persistence ** np.arange(6)
    return base, base * np.exp(drift * np.arange(6) + shocks)


def historical_trade_replay(qdata):
    """Origin-restricted Oct/March replay of frozen, revised Census quantities.

    Includes 1996–2025 episodes with no missing month in the nine-month window.
    This fixed-vintage experiment can test continuation; it does not assert that
    a re-released historical observation was known at the corresponding date.
    """
    nominal = nipa("r4/nipa_1_5_5_quarterly.json", "Q", {"exports": 46, "x_goods": 47,
                    "imports": 49, "m_goods": 50})
    raw = {"exports": census_trade_history("census_realexp.xlsx", 1),
           "imports": census_trade_history("census_realimp.xlsx", 1),
           "equipment": census_trade_history("census_realimp.xlsx", 4)}
    persistences = (0.0, .25, .5, .625, .75, .875, 1.0)
    details, q1_macro = [], []
    for name, series in raw.items():
        for y in range(1996, 2026):
            date = pd.Period(f"{y}-10", "M")
            real_window = series.reindex(pd.period_range(date-3, periods=9, freq="M"))
            if real_window.isna().any():
                continue
            ref, measured = real_window.iloc[:3].mean(), real_window.iloc[3:].to_numpy()
            actual_q4 = growth(measured[:3].mean(), ref)
            actual_q1 = growth(measured[3:].mean(), measured[:3].mean())
            for rho in persistences:
                _, paths = historical_goods_continuation(series, date, rho)
                modeled_q4 = growth(paths[:3].mean(), ref)
                modeled_q1 = growth(paths[3:].mean(), paths[:3].mean())
                details.append(dict(component=name, october=str(date), persistence=rho,
                                    projected_q4_saar_pct=modeled_q4, actual_q4_saar_pct=actual_q4,
                                    projected_q1_saar_pct=modeled_q1, actual_q1_saar_pct=actual_q1,
                                    q4_error_pp=modeled_q4-actual_q4, q1_error_pp=modeled_q1-actual_q1,
                                    six_month_rmse_log_pct=100*np.sqrt(np.mean(np.log(paths/measured)**2))))
    records = pd.DataFrame(details)
    training = records[records.october.between("2010-10", "2018-10")]
    capital_rank = []
    capital = raw["equipment"]
    for y in range(1996, 2026):
        date = pd.Period(f"{y}-10", "M")
        prior_and_future = capital.reindex(pd.period_range(date-6, periods=9, freq="M"))
        if prior_and_future.isna().any():
            continue
        actual = prior_and_future.iloc[-3:].mean()
        for name in ("q3_flat","sep_drift","carry25","carry50","carry75"):
            path, _ = capital_normal_path(capital, date, name, periods=3)
            capital_rank.append(dict(october=str(date), normal_method=name,
                                     expected_without_october_monthly_mil=path.mean(),
                                     realized_q4_monthly_mil=actual,
                                     error_log_pct=100*np.log(path.mean()/actual)))
    normal_training = pd.DataFrame(capital_rank).query("'2010-10' <= october <= '2018-10'")
    training_normal = normal_training.groupby("normal_method").error_log_pct.agg(
        lambda errors: errors.pow(2).mean()).idxmin()
    training_loss = training.groupby(["component", "persistence"]).q4_error_pp.agg(
        lambda errors: errors.pow(2).mean())
    training_rho = {component: training_loss.loc[component].idxmin() for component in raw}
    for name, series in raw.items():
        for y in range(2010, 2026):
            date = pd.Period(f"{y}-10", "M")
            sample = series.reindex(pd.period_range(date-3, periods=9, freq="M"))
            if sample.isna().any():
                continue
            ref = sample.iloc[:3].mean()
            rho = training_rho[name]
            anchor = pd.Period(f"{y}Q3")
            target = anchor+2
            past = qdata.loc[:anchor]
            latest = past[name].iloc[-1]
            prior = growth(past[name], past[name].shift()).tail(8).median()
            _, modeled = historical_goods_continuation(series, date, rho)
            if name == "equipment":
                q4_base = latest * (1+prior/100)**.25
                q1_base = q4_base * (1+prior/100)**.25
                projected, normal, _ = capital_excursion(series, date, series.loc[date],
                                                          rho, method=training_normal)
                q4 = q4_base + CAPITAL_DELIVERY_SHARE*12*(projected.iloc[:3]-normal.iloc[:3]).mean()
                q1 = q1_base + CAPITAL_DELIVERY_SHARE*12*(projected.iloc[3:]-normal.iloc[3:]).mean()
                bridge = growth(q1,q4)
            else:
                short = "x" if name == "exports" else "m"
                svc = past[f"{short}_services"]
                trend = growth(svc,svc.shift()).tail(8).median()
                svc_q = (1+trend/100)**.25
                frac = nominal.loc[anchor,f"{short}_goods"]/nominal.loc[anchor,name]
                q4 = frac * modeled[:3].mean()/ref + (1-frac)*svc_q
                q1 = frac * modeled[3:].mean()/ref + (1-frac)*svc_q**2
                bridge = growth(q1,q4)
            actual = growth(qdata.loc[target,name], qdata.loc[target-1,name])
            q1_macro.append(dict(component=name, origin_october=str(date), q1_forecast=str(target),
                                 trend_saar_pct=prior, continuation_saar_pct=bridge, actual_saar_pct=actual, training_persistence=rho,
                                 training_normal_method=training_normal if name == "equipment" else None,
                                 evaluation_split=("training_2010_2018" if target.year<=2018 else
                                     "embargo" if y==2018 else "held_out_2019_2025")))
    summary = []
    for period_set, sample in (("1996-2025", records), ("2010-2025", records[records.october.ge("2010-10")]),
                               ("training_2010_2018", training),
                               ("held_out_2019_2025", records[records.october.ge("2019-10")])):
        for (name, rho), group in sample.groupby(["component","persistence"]):
            summary.append(dict(period_set=period_set, component=name, persistence=rho, n=len(group),
                                training_selected=rho == training_rho[name],
                                production_persistence=series_persistence(name, TRADE_REVERSION),
                                q4_rmse_pp=np.sqrt(group.q4_error_pp.pow(2).mean()),
                                q1_rmse_pp=np.sqrt(group.q1_error_pp.pow(2).mean()),
                                six_month_rmse_log_pct=np.sqrt(group.six_month_rmse_log_pct.pow(2).mean())))
    macros = pd.DataFrame(q1_macro)
    weights = {}
    handoff_eval=[]
    for name, group in macros.groupby("component"):
        # October 2018 has a Q1 2019 target, so it is an embargoed bridge
        # for weight fitting and for the evaluated October 2019+ holdout.
        trial = group[group.q1_forecast.le("2018Q4")]
        held = group[group.origin_october.ge("2019-10")]
        def error(part, weight):
            return part.trend_saar_pct*(1-weight) + part.continuation_saar_pct*weight - part.actual_saar_pct
        # Compare endpoints and a candidate grid, but restrict operational weight to at most .5
        # because current October quantities are advance proxies rather than exact vintage levels.
        candidates = (0., .25, .50, .75, 1.0)
        winner=min(candidates[:3], key=lambda w: error(trial,w).abs().mean())
        weights[name]=winner
        for w in candidates:
            for split, segment in (("training_2010_2018",trial),("held_out_2019_2025",held)):
                err=error(segment,w)
                handoff_eval.append(dict(component=name,split=split,handoff_weight=w,
                                         selected=w==winner,training_persistence=training_rho[name],
                                         production_weight=PRODUCTION_HANDOFF[name],n=len(err),
                                         mae_pp=err.abs().mean(),rmse_pp=np.sqrt(err.pow(2).mean())))
    return details, summary, q1_macro, handoff_eval, weights, capital_rank


def q1_overlap(month, qdata, advance, domestic_equipment_q4):
    """Translate October's import pulse into Q1 flows under the same level dynamics.

    The impulse-free level paths retain ordinary drift. Export and import
    combinations are scaled to Q3 NIPA levels using FT900 nominal goods weights.
    The equipment level adds the seasonal-volume capital-import delivery estimate
    exactly once, consistent with the Q4 anchor.
    """
    idx = pd.period_range(OCT, periods=6, freq="M")
    q3_months = monthly_slice(ACTUAL)
    rows, monthly = [], []
    for component, side in (("exports", "X"), ("imports", "M")):
        label = {"X": "Exports", "M": "Imports"}[side]
        goods = trade_monthly("ft900_exhibit10.xlsx", 1, {"Exports", "Imports"}, label)
        goods_nominal = trade_monthly("ft900_exhibit1.xlsx", 5 if side == "X" else 8, set(), "both")
        services_nominal = trade_monthly("ft900_exhibit1.xlsx", 6 if side == "X" else 9, set(), "both")
        goods_share = goods_nominal.loc[q3_months].sum() / (goods_nominal + services_nominal).loc[q3_months].sum()
        services = (services_nominal / month.PCEPI).dropna()
        services_slope = finish_quarter(services, TARGET, 0)[2]
        services_levels = pd.Series([services.loc[SEP] * np.exp((step + 1) * services_slope)
                                     for step in range(6)], index=idx)
        nr = advance.loc[str(OCT), f"Census_GOODS_{side}"] / advance.loc[str(SEP), f"Census_GOODS_{side}"]
        price = advance.loc[str(OCT), f"BLS_GOODS_{side}_PRICE_MOM"] / 100
        output, goods_q3, base = goods_path(goods, goods.loc[SEP] * nr / (1 + price),
                                           series_persistence(component, TRADE_REVERSION),
                                           periods=6, include_baseline=True)
        for spectrum, path in (("goods_inc_october_pulse", output), ("goods_ex_october_pulse", base),
                               ("services_proxy", services_levels)):
            for tx, level in path.items():
                status = ("advance_quantity_proxy" if tx == OCT and spectrum == "goods_inc_october_pulse"
                          else "nowcast_assumption" if tx < OCT + 3 else "conditional_forecast")
                monthly.append(dict(component=component, series=spectrum, month=str(tx),
                                    real_level_million=level, status=status))
        real_service_relative = services_levels / services.loc[q3_months].mean()
        all_pulse = qdata[component].loc[ACTUAL] * (goods_share * output / goods_q3 +
                                                  (1 - goods_share) * real_service_relative)
        all_base = qdata[component].loc[ACTUAL] * (goods_share * base / goods_q3 +
                                                 (1 - goods_share) * real_service_relative)
        rows.append(overlap_row(component, all_pulse, all_base))
    capital = trade_monthly("ft900_exhibit10.xlsx", 4, {"Exports", "Imports"}, "Imports")
    nr = advance.loc[str(OCT), "Census_CAPITAL_GOODS_M"] / advance.loc[str(SEP), "Census_CAPITAL_GOODS_M"]
    price = advance.loc[str(OCT), "BLS_CAPITAL_GOODS_M_PRICE_MOM"] / 100
    capital_path, capital_base, _ = capital_excursion(capital, OCT, capital.loc[SEP] * nr / (1 + price),
                                                       series_persistence("equipment", TRADE_REVERSION))
    for spectrum, path in (("capital_import_inc_pulse", capital_path), ("capital_import_ex_pulse", capital_base)):
        for tx, level in path.items():
            status = ("advance_quantity_proxy" if tx == OCT and spectrum == "capital_import_inc_pulse"
                      else "nowcast_assumption" if tx < OCT + 3 else "conditional_forecast")
            monthly.append(dict(component="equipment", series=spectrum, month=str(tx),
                                real_level_million=level, status=status))
    # Equipment domestic Q1 trend uses the fitted Q4 domestic bridge without the surge;
    # shrink 50% to the preceding eight-quarter median, limiting persistence of Q4 acceleration.
    eight_q_median = growth(qdata.equipment, qdata.equipment.shift()).tail(8).median()
    domestic_equipment_q1 = 0.5 * (domestic_equipment_q4 + eight_q_median)
    domestic_q4 = qdata.equipment.loc[ACTUAL] * (1 + domestic_equipment_q4 / 100) ** 0.25
    domestic_q1 = domestic_q4 * (1 + domestic_equipment_q1 / 100) ** 0.25
    domestic = pd.Series([domestic_q4] * 3 + [domestic_q1] * 3, index=idx)
    # The full-equipment bridge already includes normal imports.
    all_pulse = domestic + CAPITAL_DELIVERY_SHARE * 12 * (capital_path - capital_base)
    all_base = domestic
    rows.append(overlap_row("equipment", all_pulse, all_base))
    return rows, monthly


def overlap_row(component, full, seed):
    q4 = full.iloc[:3].mean()
    q1 = full.iloc[3:].mean()
    q4_seed = seed.iloc[:3].mean()
    q1_seed = seed.iloc[3:].mean()
    return dict(component=component, q4_level_shock_pct=100 * (q4 / q4_seed - 1),
                q1_level_shock_pct=100 * (q1 / q1_seed - 1),
                q4_real_saar_mil=q4, q1_real_saar_mil=q1,
                q4_counterfactual_real_saar_mil=q4_seed, q1_counterfactual_real_saar_mil=q1_seed,
                q1_direct_qoq_saar_pct=growth(q1, q4), q1_growth_saar_pct=growth(q1, q4),
                q1_counterfactual_qoq_saar_pct=growth(q1_seed, q4_seed),
                goods_october_persistence=series_persistence(component, TRADE_REVERSION), capital_delivery_share=CAPITAL_DELIVERY_SHARE)


def inventory_candidate(month, qdata, advance, deflator_name, deflator, diagnostics, projected_months, inv_out):
    known = month.BUSINV.dropna().copy()
    # Apply the three industry total stock movement to the full September MTIS stock.
    selected = ["Census_WHOLESALE_INV", "Census_RETAIL_INV", "Census_FACTORY_INV"]
    actual = advance[selected].loc[[str(SEP), str(OCT)]].sum(axis=1)
    known.loc[OCT] = known.loc[SEP] * actual.loc[str(OCT)] / actual.loc[str(SEP)]
    defl = deflator.dropna()
    stock = (known / defl * defl.loc["2017-01":"2017-12"].mean()).dropna()
    forwards, _, slope = finish_quarter(stock, TARGET, 1)
    projected_stock_delta = 4 * (forwards.loc[OCT + 2] - stock.loc[SEP])
    prior_end = stock.loc[SEP - 3]
    previous_stock_delta = 4 * (stock.loc[SEP] - prior_end)
    denominator = qdata.gdp.loc[ACTUAL]
    monthly_investment_impulse = 400 * (projected_stock_delta - previous_stock_delta) / denominator
    # Fit inventory contributions against matched pseudo-ragged stock changes; PCE deflator is a coverage proxy.
    inv_y = nipa("nipa_1_1_2_quarterly.json", "Q", {"inventory_pp": 14}).inventory_pp
    regressors = {}
    for q in pd.period_range(START, ACTUAL, freq="Q"):
        first = q.asfreq("M", "start")
        if not {first-4, first-3, first-1, first}.issubset(stock.index):
            continue
        ending = finish_quarter(stock, q, 1)[0].iloc[-1]
        impulse = 400 * 4 * (ending - 2*stock.loc[first - 1] + stock.loc[first - 4]) / qdata.gdp.loc[q-1]
        regressors[q] = {"stock_impulse_pp": impulse, "lag_inventory_pp": inv_y.get(q - 1)}
    x = pd.DataFrame.from_dict(regressors, orient="index")
    train = x.join(inv_y.rename("y")).dropna()
    pandemic = train.index.isin(pd.period_range("2020Q1", "2021Q2", freq="Q"))
    w = np.where(pandemic, 0.25, 1.0)
    current_input = pd.Series({"stock_impulse_pp": monthly_investment_impulse, "lag_inventory_pp": inv_y.loc[ACTUAL]})
    fitted, sd, betas = ridge_predict(train.drop(columns="y"), train.y, current_input, w)
    pred = (1 - INV_MEDIAN_WEIGHT) * fitted + INV_MEDIAN_WEIGHT * train.y.median()
    eval_results = []
    for q, row in train.loc["2017Q1":].iterrows():
        past = train.loc[:q-1]
        weight = np.where(past.index.isin(pd.period_range("2020Q1", "2021Q2", freq="Q")), .25, 1)
        ridge_q, _, _ = ridge_predict(past.drop(columns="y"), past.y, row.drop("y"), weight)
        pred_q = (1-INV_MEDIAN_WEIGHT)*ridge_q + INV_MEDIAN_WEIGHT*past.y.median()
        eval_results.append(dict(deflator=deflator_name, quarter=str(q), actual_contribution_pp=row.y,
                                 forecast_contribution_pp=pred_q, actual_minus_forecast_pp=row.y-pred_q))
    for label, coeff in betas.items():
        diagnostics.append({"component": "inventory", "term": label, "coef": coeff,
                            "training_n": len(train), "in_sample_rmse": sd, "current_input": current_input.get(label)})
    for k, v in forwards.items():
        projected_months.append({"component": "inventory", "series": "deflated_end_of_month_stocks", "month": str(k),
                                 "value": v, "status": "deflated_advance" if k == OCT else "model",
                                 "series_qoq_saar_pct": None, "missing_mom_trend_pct": 100 * np.expm1(slope)})
    inv_out.append({"deflator": deflator_name,
                    "previous_inventory_investment_proxy_saar_mil": previous_stock_delta,
                    "q4_inventory_investment_proxy_saar_mil": projected_stock_delta,
                    "stock_impulse_pp": monthly_investment_impulse, "regression_raw_pp": fitted,
                    "inventory_contribution_pp": pred})
    return pred, eval_results


def inventory(month, qdata, advance, diagnostics, projected_months, inv_out):
    choices = {"PCEPI": month.PCEPI, "PPIFDG": read_alfred("PPIFDG", "r4"),
               "PPIACO": read_alfred("PPIACO", "r4")}
    results, evaluations = {}, []
    for name, index in choices.items():
        coeffs, path, facts = [], [], []
        prediction, err = inventory_candidate(month, qdata, advance, name, index, coeffs, path, facts)
        results[name] = prediction, coeffs, path, facts
        evaluations.extend(err)
    backtest = pd.DataFrame(evaluations)
    regular = backtest[~backtest.quarter.between("2020Q1", "2021Q2")]
    loss = regular.groupby("deflator").actual_minus_forecast_pp.apply(lambda x: x.abs().mean())
    preferred = loss.idxmin()
    value, coeffs, path, facts = results[preferred]
    diagnostics.extend(coeffs)
    projected_months.extend(path)
    for name in [preferred, *(n for n in results if n != preferred)]:
        d = results[name][3][0]
        d["selected"] = name == preferred
        d["backtest_mae_regular_pp"] = loss.loc[name]
        inv_out.append(d)
    residuals = regular[regular.deflator.eq(preferred)].actual_minus_forecast_pp
    scenarios = [{"inventory_case": tag, "inventory_contribution_pp": amount, "deflator": preferred}
                 for tag, amount in zip(("weak", "central", "strong"),
                     [value+residuals.quantile(.2), value, value+residuals.quantile(.8)])]
    return value, evaluations, scenarios


def pce_monthly_bridge(series, nominal_labor, deflator, real_income, origin, method):
    """Forecast next two PCE levels after one observed month without reading future PCE."""
    growths = 100 * np.log(series).diff()
    labor_growth = 100 * np.log(nominal_labor / deflator).diff()
    income_growth = 100 * np.log(real_income).diff()
    history = pd.concat({
        "pce_lag": growths.shift(),
        "pce_3m": growths.shift().rolling(3).mean(),
        "income_lag": income_growth.shift(),
        "labor_current": labor_growth,
        "y": growths,
    }, axis=1).loc["2010-01":origin].dropna()
    pandemic = history.index.isin(pd.period_range("2020-03", "2021-06", freq="M"))
    weight = np.where(pandemic, 0.15, 1.0)
    pce_path = [series.loc[origin]]
    rolling_mom = growths.loc[:origin].dropna().to_list()
    _, _, trend = finish_quarter(series, origin.asfreq("Q"), 1)
    projected_price = finish_quarter(deflator, origin.asfreq("Q"), 1)[0].loc[origin+1]
    observed_nominal = nominal_labor.get(origin+1)
    observed_labor_growth = (100 * np.log((observed_nominal / projected_price) /
                                         (nominal_labor.loc[origin] / deflator.loc[origin]))
                             if observed_nominal is not None else float("nan"))
    earned_tail = labor_growth.loc[:origin].dropna().tail(5).to_list() + [observed_labor_growth]
    carry_labor = float(np.nanmedian(earned_tail))
    carry_income = income_growth.loc[:origin].dropna().tail(6).median()
    for step in (1, 2):
        inputs = pd.Series({
            "pce_lag": rolling_mom[-1], "pce_3m": np.mean(rolling_mom[-3:]),
            "income_lag": income_growth.loc[origin] if step == 1 else carry_income,
            "labor_current": observed_labor_growth if step == 1 and np.isfinite(observed_labor_growth) else carry_labor,
        })
        ridge, _, _ = ridge_predict(history.drop(columns="y"), history.y, inputs, weight)
        rate = {"old_median": 100 * trend, "income_payroll": ridge,
                "blend": (100 * trend + ridge)/2}[method]
        rolling_mom.append(rate)
        pce_path.append(pce_path[-1] * np.exp(rate/100))
    return np.asarray(pce_path)


def pce_estimate(series, label, monthly):
    labor, income = (monthly.PAYEMS * monthly.CES0500000003).dropna(), monthly.DSPIC96.dropna()
    deflator = monthly.PCEPI.dropna()
    error_rows = []
    keys = ("old_median", "income_payroll", "blend")
    for origin in pd.period_range("2016-01", "2026-07", freq="M"):
        if origin.month not in (1, 4, 7, 10):
            continue
        q = origin.asfreq("Q")
        prev = series.loc[monthly_slice(q-1)].mean()
        obs = growth(series.loc[monthly_slice(q)].mean(), prev)
        for method in keys:
            path = pce_monthly_bridge(series, labor, deflator, income, origin, method)
            pred = growth(path.mean(), prev)
            error_rows.append(dict(component=label, quarter=str(q), method=method, forecast_saar_pct=pred,
                                   actual_saar_pct=obs, actual_minus_forecast_pp=obs-pred))
    errors = pd.DataFrame(error_rows)
    prev = series.loc[monthly_slice(ACTUAL)].mean()
    path_rates = {method: growth(pce_monthly_bridge(series, labor, deflator, income, OCT, method).mean(), prev) for method in keys}
    # Select by past expanding-window MAE outside 2020–21's exceptional shutdown/reopening.
    regular = errors[~errors.quarter.between("2020Q1", "2021Q2")]
    rm = regular.groupby("method").actual_minus_forecast_pp.apply(lambda x: x.abs().mean())
    selected = rm.idxmin()
    central = pce_monthly_bridge(series, labor, deflator, income, OCT, selected)
    # Convert empirical component growth errors into two common missing-month drift shifts,
    # preserving the observed first month rather than suppressing the October release.
    center_rate = path_rates[selected]
    errdist = regular[regular.method.eq(selected)].actual_minus_forecast_pp
    bounds = {}
    for tag, value in zip(("weak", "strong"), errdist.quantile([0.2, 0.8])):
        qrate = center_rate + value
        wanted_avg = prev * (1 + qrate/100) ** .25
        roots = np.roots((central[2], central[1], central[0]-3*wanted_avg))
        tilt = float(max(roots))
        bounds[tag] = growth(np.average(central * tilt ** np.arange(3)), prev)
    row = dict(component=label, baseline=center_rate, old_median=path_rates["old_median"],
               income_payroll=path_rates["income_payroll"], blend=path_rates["blend"],
               selected_method=selected,
               flat_october=growth(central[0], prev),
               weak=bounds["weak"], strong=bounds["strong"])
    return pd.Series(central, index=monthly_slice(TARGET)), row, error_rows


def main():
    required = ("PRRESCONS", "PCEPI", "TLNRESCONS", "TLRESCONS", "TLPBLCONS", "IPBUSEQ", "IPG334S", "NEWORDER",
                "PAYEMS", "CES0500000003", "HOUST", "PERMIT", "USGOVT", "BUSINV", "UNRATE", "DSPIC96")
    month = pd.concat([read_alfred(n) for n in required], axis=1).sort_index()
    # Separate price proxy error from missing-data decisions. Carry November PCEPI one month.
    monthly_price = month.PCEPI.copy()
    price_path = finish_quarter(monthly_price.dropna(), TARGET, 1)[0]
    monthly_price.loc[NOV] = price_path.loc[NOV]
    pct = 100 / monthly_price
    month["real_private_residential_construction"] = month.PRRESCONS * pct
    # Total nonresidential less public nonresidential isolates private construction.
    month["real_private_nonres_construction"] = (month.TLNRESCONS - month.TLPBLCONS + month.TLRESCONS - month.PRRESCONS) * pct
    month["real_public_construction"] = month.TLPBLCONS * pct
    month["real_core_orders"] = month.NEWORDER * pct
    month["real_labor_income_proxy"] = month.PAYEMS * month.CES0500000003 * pct
    monthly_pce = nipa("nipa_2_8_6_monthly.json", "M", {"goods": 2, "services": 13})
    qdata = nipa("nipa_1_5_6_quarterly.json", "Q", TARGET_LINES)
    assert max(monthly_pce.index) == OCT and max(qdata.index) == ACTUAL
    details, scenarios, months, trade_details, inv_details = [], [], [], [], []
    trade_sensitivity, delivery, validation, delivery_sensitivity = [], [], [], []
    capital_normal_sensitivity = []
    advance = read_advance()
    out = []
    pce_errors = []
    for label in ("goods", "services"):
        levels, details_pce, error = pce_estimate(monthly_pce[label], label, month)
        pce_errors.extend(error)
        pgrow = details_pce["baseline"]
        component_note = "Oct direct BEA PCE; Nov-Dec path selected by pseudo-ragged prior forecast errors: " + details_pce["selected_method"]
        out.append({"component": label, "growth_saar_pct": pgrow, "reported_unit": "% SAAR",
                    "latest_observed_month": str(OCT), "method": component_note})
        for k, v in levels.items():
            prior = monthly_pce[label].loc[SEP] if k == OCT else levels.loc[k-1]
            months.append({"component": label, "series": "bea_real_pce", "month": str(k), "value": v,
                           "status": "observed" if k == OCT else "model",
                           "series_qoq_saar_pct": pgrow, "missing_mom_trend_pct": 100 * (v/prior-1)})
        scenarios.append(details_pce)
    for label in ("residential", "equipment", "structures", "ipp", "government"):
        pgrow = fit_real_component(label, month, qdata, details, months, validation)
        method = "ridge quarterly bridge with pseudo-ragged monthly indicator growth and lagged GDP component"
        if label == "equipment":
            pgrow, stats, alternative_normals = equipment_delivery(pgrow, qdata, advance, delivery_sensitivity)
            delivery.append(stats)
            capital_normal_sensitivity.extend(alternative_normals)
            method += "; add estimated fixed-equipment deliveries only from above-normal capital-goods imports"
        out.append({"component": label, "growth_saar_pct": pgrow, "reported_unit": "% SAAR",
                    "latest_observed_month": str(NOV if label in ["ipp", "government"] else OCT),
                    "method": method})
    for label, prefix in [("exports", "X"), ("imports", "M")]:
        pgrow = trade(label, prefix, month, advance, months, trade_details, trade_sensitivity)
        out.append({"component": label, "growth_saar_pct": pgrow, "reported_unit": "% SAAR",
                    "latest_observed_month": str(OCT),
                    "method": "October Census goods advance deflated by BLS; September services + proxy; partial reversal"})
    inv, inv_eval, inv_cases = inventory(month, qdata, advance, details, months, inv_details)
    out.append({"component": "inventory", "growth_saar_pct": inv, "reported_unit": "GDP contribution pp",
                "latest_observed_month": str(OCT), "method": "December stock-change proxy with estimated GDP contribution bridge"})
    overlap, overlap_monthly = q1_overlap(month, qdata, advance, delivery[0]["equipment_proxy_pre_delivery_saar_pct"])
    trade_errors, trade_scores, q1_overlap_history, handoff_scores, weights, normal_replay = historical_trade_replay(qdata)
    for row in overlap:
        row["handoff_weight"] = PRODUCTION_HANDOFF[row["component"]]
        row["validation_weight"] = weights[row["component"]]
    dest = ROOT / "data"
    for fname, table in {
        "nowcast.csv": out, "nowcast_coefficients.csv": details, "nowcast_monthly_path.csv": months,
        "nowcast_trade_details.csv": trade_details, "nowcast_pce_flat_test.csv": scenarios,
        "nowcast_inventory_details.csv": inv_details,
        "nowcast_capital_delivery.csv": delivery, "nowcast_trade_sensitivity.csv": trade_sensitivity,
        "nowcast_component_backtest.csv": validation, "nowcast_pce_backtest.csv": pce_errors,
        "nowcast_inventory_backtest.csv": inv_eval, "nowcast_inventory_sensitivity.csv": inv_cases,
        "nowcast_trade_overlap.csv": overlap, "nowcast_trade_overlap_monthly.csv": overlap_monthly,
        "nowcast_trade_replay.csv": trade_errors, "nowcast_trade_replay_summary.csv": trade_scores,
        "nowcast_q1_handoff_replay.csv": q1_overlap_history, "nowcast_q1_handoff_scores.csv": handoff_scores,
        "nowcast_capital_absorption.csv": delivery_sensitivity,
        "nowcast_capital_normal_sensitivity.csv": capital_normal_sensitivity,
        "nowcast_capital_normal_replay.csv": normal_replay,
        "nowcast_center.csv": [{"persistence": TRADE_REVERSION, "capital_delivery_share": CAPITAL_DELIVERY_SHARE,
                                "exports_persistence": series_persistence("exports", TRADE_REVERSION),
                                "capital_persistence": series_persistence("equipment", TRADE_REVERSION)}],
        "nowcast_capital_delivery_sensitivity.csv": delivery_sensitivity,
    }.items():
        pd.DataFrame(table).to_csv(dest / fname, index=False)
    print(pd.DataFrame(out)[["component", "growth_saar_pct", "reported_unit"]].to_string(index=False))


if __name__ == "__main__":
    main()
