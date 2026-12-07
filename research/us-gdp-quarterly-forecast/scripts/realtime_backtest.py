"""Real-time GDP-only benchmarks and matching SPF horizons.

The research expenditure model has additional data; this file benchmarks
forecast difficulty and revision, it does not score that full model.
"""
from pathlib import Path
import pandas as pd
import numpy as np
from openpyxl import load_workbook

P = Path(__file__).resolve().parents[1]
OUT = P / "data" / "external"
RAW = OUT / "raw"

def book(name, sheet):
    with (RAW / name).open("rb") as f:
        w = load_workbook(f, read_only=True, data_only=True)
        return list(w[sheet].values)

matrix = book("routput.xlsx", "ROUTPUT")
vintages = pd.DataFrame(matrix[1:],columns=matrix[0]).set_index("DATE")
vintages.index = pd.PeriodIndex(vintages.index.str.replace(":", ""), freq="Q")
vintages.columns = pd.PeriodIndex(
    [f"{'19' if int(v[7:9])>=65 else '20'}{v[7:]}" for v in vintages.columns],
    freq="Q",
)
vintages = vintages.apply(pd.to_numeric, errors="coerce")
releases = book("routput_first_second_third.xlsx", "DATA")
lines = []
for row in releases:
    if not (isinstance(row[0],str) and ":Q" in row[0]):
        continue
    lines.append((row[0].replace(":", ""), *[v if isinstance(v,(int,float)) else np.nan for v in row[1:5]]))
actual = pd.DataFrame(lines,columns=["period","first_saar","second_saar","third_saar","latest_saar"]).set_index("period")
actual.index = pd.PeriodIndex(actual.index, freq="Q")
spf = book("spf_rgdp_growth.xlsx", "Median_Growth")
spf_map = {
    pd.Period(f"{int(year)}Q{int(quarter)}",freq="Q"): vals
    for year, quarter, *vals in spf[1:]
    if isinstance(year, (int,float))
}
locked_vintages = vintages.loc["1984Q1":, "2010Q1":"2026Q4"]
locked_vintages.to_csv(OUT / "realtime_gdp_vintages.csv")
actual.loc["1984Q1":].to_csv(OUT / "realtime_gdp_first_release.csv")
rows = []
for origin in pd.period_range("2010Q1", "2026Q3",freq="Q"):
    anchor = origin-1
    available = vintages[origin].dropna()
    # Even if a vintage header or template newly carries values past the forecast
    # origin, they are never eligible for training.
    assert max(available.index) <= anchor, origin
    for information, history in [
        ("ROUTPUT vintage", available), ("latest revised (pseudo)", vintages.iloc[:,-1].dropna()),
    ]:
        y = (history.loc["1984Q1":anchor].pct_change().dropna()+1)**4*100-100
        if y.index[-1]!=anchor:
            continue
        simple_average = y.mean()
        beta, *_ = np.linalg.lstsq(np.c_[np.ones(len(y) - 1), y.iloc[:-1]],y.iloc[1:],rcond=None)
        prev = y.iloc[-1]
        for h in range(1,9):
            target = anchor+h
            prev = beta[0]+beta[1]*prev
            if h not in {1,2,4,8} or target not in actual.index:
                continue
            target_actual = actual.loc[target,"first_saar" if information=="ROUTPUT vintage" else "latest_saar"]
            if pd.isna(target_actual):
                continue
            options = [("recursive_AR1",prev),("recursive_mean",simple_average)]
            if information=="ROUTPUT vintage" and h<=5 and origin in spf_map and isinstance(spf_map[origin][h-1],(int,float)):
                options.append(("SPF_median", spf_map[origin][h-1]))
            for model, pred in options:
                rows.append(dict(
                    information_set=information, origin=str(origin), training_last_period=str(anchor),
                    target=str(target), horizon_quarters=h, model=model, forecast_saar_pct=pred,
                    actual_saar_pct=target_actual, error_pp=pred-target_actual,
                    covid_target=pd.Period("2020Q1")<=target<=pd.Period("2021Q4"),
                ))
df = pd.DataFrame(rows)
df.to_csv(OUT / "realtime_gdp_backtest.csv",index=False)
summaries = []
for window,d in [("all",df),("pandemic target 2020Q1–2021Q4",df[df.covid_target]),("excluding pandemic targets",df[~df.covid_target])]:
    for keys,g in d.groupby(["information_set","model","horizon_quarters"]):
        err=g.error_pp
        summaries.append(dict(sample=window, information_set=keys[0], model=keys[1], horizon_quarters=keys[2],
                              n=len(g), bias_pp=err.mean(), mae_pp=err.abs().mean(), rmse_pp=np.sqrt((err**2).mean())))
result=pd.DataFrame(summaries)
result.to_csv(OUT / "realtime_gdp_accuracy.csv", index=False)
assert np.isclose(actual.loc["2026Q3", "first_saar"], 3.3702)
print(result.query("sample == 'all' and information_set == 'ROUTPUT vintage'").round(3).to_string(index=False))
