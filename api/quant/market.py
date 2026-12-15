"""Price data with a short cache, so one page view does not hit Yahoo many times."""
import math
import threading
import time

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
    is not mistaken for yesterday's close. Its volume is not known yet, so it is 0."""
    if len(df) < 2 or not math.isnan(df["Close"].iloc[-1]):
        return df
    try:
        price = float(stock.fast_info.last_price)
    except Exception:
        return df
    if not price > 0:
        return df
    df = df.copy()
    row = df.index[-1]
    for col in ("Open", "High", "Low", "Close"):
        if math.isnan(df.at[row, col]):
            df.at[row, col] = price
    if math.isnan(df.at[row, "Volume"]):
        df.at[row, "Volume"] = 0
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
