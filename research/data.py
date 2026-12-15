"""Downloads and caches the daily prices used for training and testing."""
from pathlib import Path

import pandas as pd
import yfinance as yf

START = "2010-01-01"
CACHE = Path(__file__).with_name("prices.pkl")

# Large, liquid companies chosen today, so companies that failed are missing.
# That is survivorship bias: it flatters "just hold" and every long strategy here.
NSE = """RELIANCE TCS INFY HDFCBANK ICICIBANK SBIN AXISBANK KOTAKBANK ITC HINDUNILVR LT
BHARTIARTL SUNPHARMA CIPLA DRREDDY MARUTI M&M HEROMOTOCO ASIANPAINT TITAN ULTRACEMCO GRASIM
NTPC POWERGRID ONGC COALINDIA BPCL TATASTEEL JSWSTEEL HINDALCO WIPRO HCLTECH TECHM BAJFINANCE
NESTLEIND BRITANNIA""".split()
US = """AAPL MSFT NVDA AMZN GOOGL JPM BAC XOM CVX KO PEP JNJ PFE MRK WMT COST HD MCD NKE DIS
INTC CSCO ORCL IBM CAT BA GE MMM UNH VZ T PG TSLA AMD""".split()
TICKERS = [t + ".NS" for t in NSE] + US
INDEX = {"IN": "^NSEI", "US": "^GSPC"}


def market_of(ticker: str) -> str:
    return "IN" if ticker.endswith((".NS", ".BO")) else "US"


def load() -> dict[str, pd.DataFrame]:
    if CACHE.exists():
        return pd.read_pickle(CACHE)
    raw = yf.download(TICKERS + list(INDEX.values()), start=START, auto_adjust=True,
                      progress=False, group_by="ticker")
    out = {}
    for t in TICKERS + list(INDEX.values()):
        df = raw[t][["Open", "High", "Low", "Close", "Volume"]].dropna()
        if len(df) > 500:
            out[t] = df
        else:
            print("skipped, too little data:", t, len(df))
    pd.to_pickle(out, CACHE)
    return out


if __name__ == "__main__":
    d = load()
    print(len(d), "series")
    for t, df in d.items():
        big = df.Close.pct_change().abs()
        if big.max() > 0.3:
            print(t, len(df), df.index[0].date(), "largest daily move", round(big.max(), 2), big.idxmax().date())
