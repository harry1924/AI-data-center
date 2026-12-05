"""Ragged-edge Q4-2026 expenditure bridge frozen on December 4 US Eastern Time."""
import calendar
from pathlib import Path
import json

import numpy as np
import pandas as pd
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "nowcast_raw"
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


def read_alfred(name):
    df = pd.read_csv(RAW / f"{name}.csv")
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


def goods_path(actual, october, persistence):
    mean_q3 = actual.reindex(monthly_slice(ACTUAL)).mean()
    drift = np.log(actual).diff().tail(12).median()
    drift = float(np.clip(drift, -TRADE_MONTHLY_TREND_CAP, TRADE_MONTHLY_TREND_CAP))
    log_gap = np.log(october / mean_q3)
    vals = [mean_q3 * np.exp(step * drift + log_gap * persistence ** step) for step in (0, 1, 2)]
    return pd.Series(vals, index=monthly_slice(TARGET)), mean_q3


def trade(name, prefix, month, advance, projected_months, notes, sensitivity):
    side = "Exports" if prefix == "X" else "Imports"
    goods = trade_monthly("ft900_exhibit10.xlsx", 1, {"Exports", "Imports"}, side)
    services = trade_monthly("ft900_exhibit1.xlsx", 6 if prefix == "X" else 9, set(), "both") / month.PCEPI
    service_output, svc_growth, _ = finish_quarter(services.dropna(), TARGET, 0)
    n = f"Census_GOODS_{prefix}"
    price = advance.loc[str(OCT), f"BLS_GOODS_{prefix}_PRICE_MOM"] / 100
    oct_ratio = advance.loc[str(OCT), n] / advance.loc[str(SEP), n] / (1 + price)
    october = goods.loc[SEP] * oct_ratio
    output, q3 = goods_path(goods, october, TRADE_REVERSION)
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
    for p in (0.25, TRADE_REVERSION, 1.0):
        alternative = goods_path(goods, october, p)[0]
        sensitivity.append({"component": name, "persistence": p,
                            "growth_saar_pct": aggregate(growth(alternative.mean(), q3))})
    notes.append({"component": name, "q3_nominal_goods_weight": goods_share,
                  "goods_growth_saar_pct": goods_growth, "services_growth_saar_pct": svc_growth,
                  "oct_goods_deflated_mom_pct": 100 * (oct_ratio - 1), "aggregate_growth_saar_pct": result})
    return result


def equipment_delivery(pgrow, qdata, advance, sensitivity):
    capital = trade_monthly("ft900_exhibit10.xlsx", 4, {"Exports", "Imports"}, "Imports")
    factor = advance.loc[str(OCT), "Census_CAPITAL_GOODS_M"] / advance.loc[str(SEP), "Census_CAPITAL_GOODS_M"]
    price = advance.loc[str(OCT), "BLS_CAPITAL_GOODS_M_PRICE_MOM"] / 100
    real_oct = capital.loc[SEP] * factor / (1 + price)
    projected, q3 = goods_path(capital, real_oct, TRADE_REVERSION)
    excess = 12 * (projected.mean() - q3)  # monthly volume to comparable SAAR, million 2017 USD
    previous_equip = qdata.equipment.loc[ACTUAL]
    prior_trend = (1 + pgrow / 100) ** 0.25
    total_rate = growth(previous_equip * prior_trend + CAPITAL_DELIVERY_SHARE * excess, previous_equip)
    for persistence in (0.25, TRADE_REVERSION, 1.00):
        optional_path, _ = goods_path(capital, real_oct, persistence)
        volume_delta = 12 * (optional_path.mean() - q3)
        for share in (0, CAPITAL_DELIVERY_SHARE, 0.60):
            forecast = growth(previous_equip * prior_trend + share * volume_delta, previous_equip)
            sensitivity.append({"persistence": persistence, "capital_delivery_share": share,
                                "capital_goods_import_volume_delta_saar_mil": volume_delta,
                                "equipment_growth_saar_pct": forecast})
    return total_rate, {"equipment_proxy_pre_delivery_saar_pct": pgrow,
                        "q3_relevant_capital_goods_import_monthly_mil": q3,
                        "q4_relevant_capital_goods_import_monthly_mil": projected.mean(),
                        "capital_goods_import_volume_delta_saar_mil": excess,
                        "assumed_capital_import_current_quarter_delivery_share": CAPITAL_DELIVERY_SHARE,
                        "equipment_growth_saar_pct": total_rate}


def inventory(month, qdata, advance, diagnostics, projected_months, inv_out):
    known = month.BUSINV.dropna().copy()
    # Apply the three industry total stock movement to the full September MTIS stock.
    selected = ["Census_WHOLESALE_INV", "Census_RETAIL_INV", "Census_FACTORY_INV"]
    actual = advance[selected].loc[[str(SEP), str(OCT)]].sum(axis=1)
    known.loc[OCT] = known.loc[SEP] * actual.loc[str(OCT)] / actual.loc[str(SEP)]
    defl = month.PCEPI.dropna()
    stock = (known / defl * 100).dropna()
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
    for label, coeff in betas.items():
        diagnostics.append({"component": "inventory", "term": label, "coef": coeff,
                            "training_n": len(train), "in_sample_rmse": sd, "current_input": current_input.get(label)})
    for k, v in forwards.items():
        projected_months.append({"component": "inventory", "series": "deflated_end_of_month_stocks", "month": str(k),
                                 "value": v, "status": "deflated_advance" if k == OCT else "model",
                                 "series_qoq_saar_pct": None, "missing_mom_trend_pct": 100 * np.expm1(slope)})
    inv_out.append({"previous_inventory_investment_proxy_saar_mil": previous_stock_delta,
                    "q4_inventory_investment_proxy_saar_mil": projected_stock_delta,
                    "stock_impulse_pp": monthly_investment_impulse, "regression_raw_pp": fitted,
                    "inventory_contribution_pp": pred})
    return pred


def main():
    required = ("PRRESCONS", "PCEPI", "TLNRESCONS", "TLRESCONS", "TLPBLCONS", "IPBUSEQ", "IPG334S", "NEWORDER",
                "PAYEMS", "CES0500000003", "HOUST", "PERMIT", "USGOVT", "BUSINV", "UNRATE")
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
    advance = read_advance()
    out = []
    for label in ("goods", "services"):
        levels, pgrow, slope = finish_quarter(monthly_pce[label], TARGET, 1)
        component_note = "Oct direct BEA PCE; Nov-Dec median-based monthly drift"
        out.append({"component": label, "growth_saar_pct": pgrow, "reported_unit": "% SAAR",
                    "latest_observed_month": str(OCT), "method": component_note})
        for k, v in levels.items():
            months.append({"component": label, "series": "bea_real_pce", "month": str(k), "value": v,
                           "status": "observed" if k == OCT else "model",
                           "series_qoq_saar_pct": pgrow, "missing_mom_trend_pct": 100 * np.expm1(slope)})
        scenarios.append({"component": label, "baseline": pgrow,
                          "flat_october": growth(levels.loc[OCT], monthly_pce.loc[monthly_slice(ACTUAL), label].mean())})
    for label in ("residential", "equipment", "structures", "ipp", "government"):
        pgrow = fit_real_component(label, month, qdata, details, months, validation)
        method = "ridge quarterly bridge with pseudo-ragged monthly indicator growth and lagged GDP component"
        if label == "equipment":
            pgrow, stats = equipment_delivery(pgrow, qdata, advance, delivery_sensitivity)
            delivery.append(stats)
            method += "; add assumed domestic fixed-equipment deliveries from advance capital-goods imports"
        out.append({"component": label, "growth_saar_pct": pgrow, "reported_unit": "% SAAR",
                    "latest_observed_month": str(NOV if label in ["ipp", "government"] else OCT),
                    "method": method})
    for label, prefix in [("exports", "X"), ("imports", "M")]:
        pgrow = trade(label, prefix, month, advance, months, trade_details, trade_sensitivity)
        out.append({"component": label, "growth_saar_pct": pgrow, "reported_unit": "% SAAR",
                    "latest_observed_month": str(OCT),
                    "method": "October Census goods advance deflated by BLS; September services + proxy; partial reversal"})
    inv = inventory(month, qdata, advance, details, months, inv_details)
    out.append({"component": "inventory", "growth_saar_pct": inv, "reported_unit": "GDP contribution pp",
                "latest_observed_month": str(OCT), "method": "December stock-change proxy with estimated GDP contribution bridge"})
    dest = ROOT / "data"
    for fname, table in {
        "nowcast.csv": out, "nowcast_coefficients.csv": details, "nowcast_monthly_path.csv": months,
        "nowcast_trade_details.csv": trade_details, "nowcast_pce_flat_test.csv": scenarios,
        "nowcast_inventory_details.csv": inv_details,
        "nowcast_capital_delivery.csv": delivery, "nowcast_trade_sensitivity.csv": trade_sensitivity,
        "nowcast_component_backtest.csv": validation,
        "nowcast_capital_delivery_sensitivity.csv": delivery_sensitivity,
    }.items():
        pd.DataFrame(table).to_csv(dest / fname, index=False)
    print(pd.DataFrame(out)[["component", "growth_saar_pct", "reported_unit"]].to_string(index=False))


if __name__ == "__main__":
    main()
