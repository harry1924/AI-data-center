"""Research stock revaluation, holder coverage, nowcast, and two AI proxies."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"
LAST_OFFICIAL = pd.Timestamp("2026-04-01")
CUTOFF = pd.Timestamp("2026-12-03")
SPLITS = {
    "NVDA": [(20210720, 4), (20240610, 10)],
    "AMZN": [(20220606, 20)],
    "GOOG": [(20220718, 20)],
    "AVGO": [(20240715, 10)],
}
COMMON_OLD, COMMON_NEW = "2011-01-01", "2019-12-31"
FIRMS = pd.read_csv(RAW / "ai_exposure_rules.csv").set_index("ticker")
OFFICIAL = {
    "gain_official_bn": "BOGZ1FR153064475Q",
    "balance_official_bn": "BOGZ1FL153064475Q",
    "transaction_nsa_bn": "BOGZ1FU153064475Q",
    "transaction_reported_fa_bn": "BOGZ1FA153064475Q",
    "direct_corporate_revaluation_bn": "BOGZ1FR153064105Q",
    "direct_mutual_fund_revaluation_bn": "BOGZ1FR153064205Q",
    "public_market_cap_bn": "BOGZ1LM883164115Q",
    "etf_cap_bn": "BOGZ1LM564090005Q",
    "cef_cap_bn": "BOGZ1LM554090005Q",
    "gse_cap_bn": "BOGZ1LM403164105Q",
}


def fred(code):
    data = pd.read_csv(RAW / f"{code}.csv", index_col="observation_date", parse_dates=["observation_date"])
    return data[code].loc[:CUTOFF]


def gather_official():
    official = pd.DataFrame({name: fred(code) / 1000 for name, code in OFFICIAL.items()})
    official["balance_change_bn"] = official["balance_official_bn"].diff()
    official["implied_other_bn"] = official["balance_change_bn"] - official["gain_official_bn"] - official["transaction_nsa_bn"]
    official["market_ex_wrappers_bn"] = (official["public_market_cap_bn"] - official["etf_cap_bn"] -
                                         official["cef_cap_bn"] - official["gse_cap_bn"])
    official = official.loc[:LAST_OFFICIAL]
    rebuilt = official["gain_official_bn"] + official["transaction_nsa_bn"] + official["implied_other_bn"]
    np.testing.assert_allclose(official["balance_change_bn"], rebuilt, equal_nan=True)
    return official


def series_for_allocation(official):
    data_us = pd.read_csv(RAW / "exposure_2026Q2.csv")
    us = data_us.loc[(data_us["估计方法"] == "比例分配") &
                     (data_us["穿透渠道"] == "家庭权益敞口合计"), "名义十亿美元"].item()
    data_fx = pd.read_csv(RAW / "overseas_exposure_2026Q2.csv", index_col="渠道")
    fx = data_fx.loc["家庭海外权益合计", "海外普通股代理"]
    end_balance = official.at[LAST_OFFICIAL, "balance_official_bn"]
    return us / end_balance, fx / end_balance


def factor_path():
    closes = pd.read_csv(RAW / "market_monthly_close.csv", parse_dates=["date"]).set_index("date")
    markers = closes.copy()
    markers["DGS10"] = fred("DGS10").resample("ME").last().reindex(closes.index)
    markers["VIXCLS"] = fred("VIXCLS").resample("ME").last().reindex(closes.index)
    moves = np.log(markers[["VTI", "ACWX", "RSP", "SPY", *FIRMS.index]]).diff()
    controls = pd.DataFrame({
        "market": moves["RSP"],
        "rates": markers["DGS10"].diff() / 100,
        "volatility": np.log(markers["VIXCLS"]).diff(),
    })
    forecasts = {}
    coefficients = []
    for t in ["VTI", "SPY", *FIRMS.index]:
        training = pd.concat([moves[t].rename("target"), controls], axis=1).loc[COMMON_OLD:COMMON_NEW].dropna()
        # The fitted no-AI proxy retains broad market/rate/risk factors,
        # excludes unconditional historical alpha, and is applied without retraining.
        beta = np.linalg.lstsq(training[controls.columns], training["target"], rcond=None)[0]
        forecasts[t] = controls @ beta
        coefficients.append([t, *beta, len(training)])
    pd.DataFrame(coefficients, columns=["ticker", *controls.columns, "pre_2020_months"]).to_csv(
        OUT / "ai_factor_coefficients.csv", index=False)
    expected = pd.DataFrame(forecasts).resample("QS").sum(min_count=1).pipe(np.expm1)
    returns = moves.resample("QS").sum(min_count=1).pipe(np.expm1)
    return closes, expected, returns


def split_multiplier(ticker, reporting_period, filing_day, shares):
    date = int(reporting_period.replace("-", ""))
    filed = int(filing_day.replace("-", ""))
    factor = 1
    for split_date, ratio in SPLITS.get(ticker, []):
        if date < split_date:
            # Some firms report a pre-split period in post-split shares promptly.
            normalized = filed >= split_date and ((ticker == "NVDA" and shares >= 2e9 and split_date == 20210720) or
                         (ticker == "NVDA" and shares >= 20e9 and split_date == 20240610) or
                         (ticker == "AMZN" and shares >= 8e9) or
                         (ticker == "GOOG" and shares >= 10e9) or
                         (ticker == "AVGO" and shares >= 4e9))
            if not normalized:
                factor *= ratio
    return factor


def historic_share(facts, ticker, quarter):
    date = quarter.strftime("%Y-%m-%d")
    valid = facts.loc[(facts.ticker == ticker) & (facts.filed < date) & (facts.end < date)]
    if ticker == "META":
        valid = valid.loc[valid.concept.eq("WeightedAverageNumberOfSharesOutstandingBasic")].copy()
        span = (pd.to_datetime(valid["end"]) - pd.to_datetime(valid["start"])).dt.days
        valid = valid.loc[span.between(70, 115)]
    if ticker == "GOOG":
        valid = valid.loc[valid.concept.eq("CommonStockSharesOutstanding")]
    row = valid.sort_values(["end", "filed"]).iloc[-1]
    multiplier = split_multiplier(ticker, row.end, row.filed, row.val)
    return row, multiplier


def build():
    official = gather_official()
    us_share, fx_share = series_for_allocation(official)
    closes, expected, returns = factor_path()
    data = official.join(returns[["VTI", "ACWX", "RSP"]].add_prefix("return_"), how="outer")
    data = data.loc["2009-04-01":"2026-10-01"].copy()
    data["initial_balance_bn"] = data["balance_official_bn"].shift()
    excluded = 1 - us_share - fx_share
    data["market_us_gain_bn"] = data["initial_balance_bn"] * us_share * data["return_VTI"]
    data["market_fx_gain_bn"] = data["initial_balance_bn"] * fx_share * data["return_ACWX"]
    train = data.loc["2010":"2021"].dropna(subset=["gain_official_bn", "return_VTI", "return_ACWX"])
    excluded_return = ((train["gain_official_bn"] - train["market_us_gain_bn"] - train["market_fx_gain_bn"]) /
                       train["initial_balance_bn"] / excluded)
    beta_excluded = np.dot(train["return_VTI"], excluded_return) / np.dot(train["return_VTI"], train["return_VTI"])
    data["market_excluded_gain_bn"] = data["initial_balance_bn"] * excluded * beta_excluded * data["return_VTI"]
    data["market_proxy_broad_bn"] = data[["market_us_gain_bn", "market_fx_gain_bn", "market_excluded_gain_bn"]].sum(axis=1, min_count=3)
    data["market_holdout_error_bn"] = data["market_proxy_broad_bn"] - data["gain_official_bn"]
    data["gain_all_bn"] = data["gain_official_bn"]
    data["gain_eligible_bn"] = data["gain_official_bn"] * (us_share + fx_share)
    data["gain_ai_bottom_bn"] = np.nan
    data["gain_ai_top_bn"] = np.nan
    data["gain_ai_top_spy_bn"] = np.nan
    data["status"] = "published"
    data["coverage_published"] = "official_Z1"
    observed = pd.read_csv(RAW / "market_actual_close_dates.csv", parse_dates=["date"]).set_index("date")
    data["market_cutoff"] = observed["VTI_observed"].resample("QS").last().reindex(data.index)
    data["us_eligible_opening_bn"] = data["initial_balance_bn"] * us_share
    data["foreign_eligible_opening_bn"] = data["initial_balance_bn"] * fx_share
    data["market_ex_wrappers_opening_bn"] = official["market_ex_wrappers_bn"].shift().reindex(data.index)
    data["gain_all_zero_bn"] = data["gain_all_bn"]
    data["gain_eligible_zero_bn"] = data["gain_eligible_bn"]

    for date in data.index[data.index > LAST_OFFICIAL]:
        past = date - pd.offsets.QuarterBegin(startingMonth=1)
        first = data.at[past, "balance_official_bn"]
        if pd.isna(first):
            first = data.at[past, "initial_balance_bn"] + data.at[past, "gain_all_bn"]
        us_balance = data.at[past, "us_eligible_opening_bn"] + data.at[past, "market_us_gain_bn"]
        fx_balance = data.at[past, "foreign_eligible_opening_bn"] + data.at[past, "market_fx_gain_bn"]
        if pd.notna(data.at[past, "balance_official_bn"]):
            us_balance = first * us_share
            fx_balance = first * fx_share
        proxy = {
            "initial_balance_bn": first,
            "us_eligible_opening_bn": us_balance,
            "foreign_eligible_opening_bn": fx_balance,
            "market_us_gain_bn": us_balance * data.at[date, "return_VTI"],
            "market_fx_gain_bn": fx_balance * data.at[date, "return_ACWX"],
            "market_excluded_gain_bn": (first-us_balance-fx_balance) * beta_excluded * data.at[date, "return_VTI"],
            "market_ex_wrappers_opening_bn": (official.at[past, "market_ex_wrappers_bn"] if past in official.index
                else data.at[past, "market_ex_wrappers_opening_bn"] * (1 + data.at[past, "return_VTI"])),
            "status": "nowcast" if date.month == 7 else "nowcast_partial",
            "coverage_published": "price_proxy",
            "gain_all_zero_bn": 0.,
            "gain_eligible_zero_bn": 0.,
        }
        for key, value in proxy.items():
            data.at[date,key] = value
        data.at[date, "gain_eligible_bn"] = proxy["market_us_gain_bn"] + proxy["market_fx_gain_bn"]
        data.at[date, "gain_all_bn"] = data.at[date, "gain_eligible_bn"] + proxy["market_excluded_gain_bn"]
        data.at[date, "market_proxy_broad_bn"] = data.at[date, "gain_all_bn"]
        if date.month == 10:
            data.at[date, "market_cutoff"] = CUTOFF.strftime("%Y-%m-%d")

    shares = pd.read_csv(RAW / "sec_share_facts.csv", dtype={"filed": str, "end": str})
    lines = []
    for date in data.loc["2020":].index:
        sprice = closes.loc[closes.index < date].iloc[-1]
        level = data.at[date, "us_eligible_opening_bn"]
        denominator = data.at[date, "market_ex_wrappers_opening_bn"]
        data.at[date, "gain_ai_top_bn"] = level * (returns.at[date, "VTI"] - expected.at[date, "VTI"])
        data.at[date, "gain_ai_top_spy_bn"] = level * (returns.at[date, "SPY"] - expected.at[date, "SPY"])
        acc = 0.
        for firm, rules in FIRMS.iterrows():
            entry, multiplier = historic_share(shares, firm, date)
            cap = entry.val * multiplier * sprice[firm] / 1e9
            weight = cap / denominator
            assert 0 < weight < .20, (firm, date, weight)
            alpha = rules["exposure_2020_22"] if date.year <= 2022 else rules["exposure_2023_forward"]
            excess = returns.at[date, firm] - expected.at[date, firm]
            gain = level * weight * alpha * excess
            lines.append([date, firm, entry.end, entry.filed, entry.accn, entry.concept, entry.val, multiplier,
                          sprice[firm], cap, denominator, weight, alpha, returns.at[date, firm],
                          expected.at[date, firm], gain])
            acc += gain
        data.at[date, "gain_ai_bottom_bn"] = acc
    pd.DataFrame(lines, columns=["date", "ticker", "shares_period", "shares_filed", "accession", "concept",
        "shares_reported", "split_multiplier", "opening_price", "opening_cap_bn", "us_ex_wrappers_cap_bn",
        "market_weight", "ai_exposure_part", "price_return", "common_return", "ai_gain_bn"]).to_csv(
        OUT/"ai_attribution_firm_quarter.csv", index=False)
    known = data.index <= LAST_OFFICIAL
    data["gain_ai_bottom_zero_bn"] = data["gain_ai_bottom_bn"].where(known, 0.)
    data["gain_ai_top_zero_bn"] = data["gain_ai_top_bn"].where(known, 0.)
    data["eligible_share_jun26_proxy"] = us_share + fx_share
    data["excluded_market_beta"] = beta_excluded
    data.index.name = "date"
    data = data.loc["2010":]
    np.testing.assert_allclose(data.loc["2026-07-01":, "gain_all_bn"], data.loc["2026-07-01":, "market_proxy_broad_bn"])
    assert data.loc["2026-07-01":, "gain_official_bn"].isna().all()
    assert data.loc["2026-07-01":, "gain_all_zero_bn"].eq(0).all()
    assert data[["gain_all_bn", "gain_eligible_bn"]].notna().all().all()
    assert data.loc["2020":, ["gain_ai_bottom_bn", "gain_ai_top_bn"]].notna().all().all()
    data.to_csv(OUT / "equity_inputs.csv")
    errors = data.loc["2022":"2026-04-01", "market_holdout_error_bn"]
    report = pd.DataFrame({"broad_market_proxy": {
        "holdout_quarters": len(errors), "bias_bn": errors.mean(),
        "mean_absolute_error_bn": errors.abs().mean(), "root_mean_square_error_bn": np.sqrt(np.mean(errors**2)),
        "largest_absolute_error_bn": errors.abs().max(),
        "US_listed_share": us_share, "foreign_listed_share": fx_share,
        "excluded_equity_beta": beta_excluded}})
    report.to_csv(OUT / "market_nowcast_holdout.csv", index_label="metric")

if __name__ == "__main__":
    build()
