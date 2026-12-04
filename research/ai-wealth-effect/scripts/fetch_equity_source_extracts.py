"""Re-fetch public market closes and point-in-time SEC share facts (optional network)."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import pandas as pd

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
STOCK_CIKS = {"NVDA": "0001045810", "MSFT": "0000789019", "AMZN": "0001018724",
              "GOOG": "0001652044", "META": "0001326801", "ORCL": "0001341439",
              "AVGO": "0001730168", "AMD": "0000002488"}
TICKERS = ["VTI", "ACWX", "RSP", "SPY", *STOCK_CIKS, "GSPC"]
CUTOFF = "2026-12-03"
FRED_ALIASES = ["BOGZ1FR153064475Q", "BOGZ1FL153064475Q", "BOGZ1FA153064475Q",
                "BOGZ1FU153064475Q", "BOGZ1FR153064105Q", "BOGZ1FR153064205Q",
                "BOGZ1LM883164115Q", "BOGZ1LM564090005Q", "BOGZ1LM554090005Q",
                "BOGZ1LM403164105Q", "DGS10", "VIXCLS", "SP500", "NASDAQCOM",
                "GDPC1", "DPCERD3Q086SBEA"]


def fetch(url, agent):
    with urlopen(Request(url, headers={"User-Agent": agent}), timeout=30) as stream:
        return stream.read()


def fetch_market(symbol):
    ticker = "^GSPC" if symbol == "GSPC" else symbol
    query = urlencode({"period1": int(datetime(2000, 1, 1, tzinfo=timezone.utc).timestamp()),
                       "period2": int(datetime(2026, 12, 4, tzinfo=timezone.utc).timestamp()),
                       "interval": "1d"})
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker)}?{query}"
    market = json.loads(fetch(url, "Mozilla/5.0"))["chart"]["result"][0]
    prices = market["indicators"]["quote"][0]["close"]
    days = pd.to_datetime(market["timestamp"], unit="s", utc=True).tz_convert("America/New_York")
    series = pd.Series(prices, index=days.tz_localize(None).normalize(), name=symbol).loc[:CUTOFF].dropna()
    closed = series.resample("ME").last()
    observed = series.index.to_series().resample("ME").last().rename(f"{symbol}_observed")
    return closed, observed


def fetch_sec(symbol, agent):
    cik = STOCK_CIKS[symbol]
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    facts = json.loads(fetch(url, agent))["facts"]
    concepts = [("dei", "EntityCommonStockSharesOutstanding"),
                ("us-gaap", "CommonStockSharesOutstanding"),
                ("us-gaap", "WeightedAverageNumberOfSharesOutstandingBasic")]
    for ns, concept in concepts:
        for row in facts.get(ns, {}).get(concept, {}).get("units", {}).get("shares", []):
            if row.get("filed", "")[:4] >= "2018" and row.get("end", "")[:4] >= "2018" and row["filed"] <= CUTOFF:
                yield dict(ticker=symbol, cik=int(cik), concept=concept, **row)


def fetch_fred(code):
    payload = fetch(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}", "Mozilla/5.0")
    frame = pd.read_csv(BytesIO(payload))
    frame = frame.loc[frame["observation_date"].le(CUTOFF)]
    if code.startswith("BOGZ1"):
        frame = frame.loc[frame["observation_date"].le("2026-04-01")]
    elif code in {"GDPC1", "DPCERD3Q086SBEA"}:
        frame = frame.loc[frame["observation_date"].le("2026-07-01")]
    return code, frame


if __name__ == "__main__":
    cli = ArgumentParser()
    cli.add_argument("--destination", type=Path, required=True, help="Write new extracts to this separate directory.")
    cli.add_argument("--sec-user-agent", required=True, help="Your identifying SEC user agent with contact information.")
    args = cli.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        feeds = list(pool.map(fetch_market, TICKERS))
        series = list(pool.map(fetch_fred, FRED_ALIASES))
    prices, observations = zip(*feeds)
    pd.concat(prices, axis=1).loc["2008-04":].to_csv(args.destination / "market_monthly_close.csv", index_label="date")
    pd.concat(observations, axis=1).loc["2008-04":].to_csv(args.destination / "market_actual_close_dates.csv", index_label="date")
    for code, frame in series:
        frame.to_csv(args.destination / f"{code}.csv", index=False)
    sec = [row for ticker in STOCK_CIKS for row in fetch_sec(ticker, args.sec_user_agent)]
    pd.DataFrame(sec).to_csv(args.destination / "sec_share_facts.csv", index=False)
