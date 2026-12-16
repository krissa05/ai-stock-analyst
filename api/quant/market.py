"""Price data with a short cache, so one page view does not hit Yahoo many times."""
import math
import os
import threading
import time

import httpx
import yfinance as yf

_cache: dict = {}
_lock = threading.Lock()
MAX_ITEMS = 300


def cached(key, seconds, make):
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > now:
            return hit[1]
    value = make()  # errors are raised, not cached
    with _lock:
        if len(_cache) >= MAX_ITEMS:
            for k in sorted(_cache, key=lambda k: _cache[k][0])[: MAX_ITEMS // 3]:
                del _cache[k]
        _cache[key] = (now + seconds, value)
    return value


def clear():
    with _lock:
        _cache.clear()


def market_of(ticker: str):
    """The model was trained on Indian and US shares only."""
    if ticker.endswith((".NS", ".BO")):
        return "IN"
    return None if "." in ticker or "^" in ticker or "=" in ticker or "-" in ticker else "US"


def currency_symbol(ticker: str) -> str:
    suffix = ticker.rsplit(".", 1)[-1] if "." in ticker else ""
    return {"NS": "₹", "BO": "₹", "KS": "₩", "KQ": "₩", "T": "¥", "L": "GBp ",
            "HK": "HK$", "AX": "A$", "": "$"}.get(suffix, "")


def fill_today(df, stock):
    """Yahoo can list today with blank prices. Use the live price for that row, so it
    is not mistaken for yesterday's close."""
    if len(df) < 2 or not math.isnan(df["Close"].iloc[-1]):
        return df
    def live(name, default):
        try:
            value = float(getattr(stock.fast_info, name))
            return value if value > 0 else default
        except Exception:
            return default
    price = live("last_price", None)
    if price is None:
        return df
    today = {"Open": live("open", price), "Close": price, "Volume": live("last_volume", 0)}
    today["High"] = max(live("day_high", price), price, today["Open"])
    today["Low"] = min(live("day_low", price), price, today["Open"])
    df = df.copy()
    row = df.index[-1]
    for col, value in today.items():
        if math.isnan(df.at[row, col]):
            df.at[row, col] = value
    return df


def daily(ticker: str, period: str):
    """Daily prices. Yahoo sometimes returns nothing for a valid ticker, so try twice."""
    def fetch():
        for attempt in range(2):
            try:
                stock = yf.Ticker(ticker)
                df = fill_today(stock.history(period=period, auto_adjust=True), stock)
                df = df.dropna(subset=["Open", "High", "Low", "Close"])
                if len(df) >= 2:
                    return df
            except Exception:
                pass
            if attempt == 0:
                time.sleep(0.4)
        raise ValueError(f"No price data for {ticker} right now.")
    return cached(("daily", ticker, period), 600, fetch)


FUNDAMENTALS = ("trailingPE", "priceToBook", "returnOnEquity", "debtToEquity",
                "profitMargins", "revenueGrowth", "trailingEps", "dividendYield")
LIVE_DATA = os.getenv("LIVE_DATA_URL", "https://raw.githubusercontent.com/krissa05/ai-stock-analyst/live-record").rstrip("/")


def yahoo_company(ticker: str) -> dict:
    """Name and key figures straight from Yahoo, or {} if it sends none."""
    try:
        info = yf.Ticker(ticker).info or {}
    except Exception:
        return {}
    if all(info.get(k) is None for k in FUNDAMENTALS):
        return {}
    return {k: info[k] for k in ("longName", *FUNDAMENTALS) if info.get(k) is not None}


def live_data(name: str, seconds=1800) -> dict:
    """A file saved by the daily GitHub job, or {} if it cannot be reached."""
    def fetch():
        r = httpx.get(f"{LIVE_DATA}/{name}", timeout=8)
        r.raise_for_status()
        return r.json()
    try:
        return cached(("live", name), seconds, fetch)
    except Exception:
        return {}


def company(ticker: str) -> dict:
    """Company figures. Yahoo does not send them to every server, so fall back to the
    weekly copy. `as_of` is set only when the copy is used."""
    def fetch():
        found = yahoo_company(ticker) or live_data("companies.json").get(ticker)
        if not found:
            raise LookupError(ticker)  # not cached, so it is tried again
        return found
    try:
        return cached(("company", ticker), 3600, fetch)
    except LookupError:
        return {}


def headlines(ticker: str, limit=6):
    def fetch():
        try:
            items = yf.Ticker(ticker).news or []
        except Exception:
            return []
        out = []
        for item in items:
            c = item.get("content") or item
            if c.get("title"):
                out.append({"title": c["title"][:200], "date": str(c.get("pubDate", ""))[:10],
                            "source": (c.get("provider") or {}).get("displayName", "")})
        return out[:limit]
    return cached(("news", ticker), 900, fetch)
