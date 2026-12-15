"""Turns the trained model and today's prices into what the app shows."""
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import engine, market

MODEL_DIR = Path(__file__).parents[1] / "model"
INDEX = {"IN": "^NSEI", "US": "^GSPC"}
PLAIN = {
    "ret_5": "5-day move", "ret_21": "1-month move", "ret_63": "3-month move", "ret_126": "6-month move",
    "mom_12_1": "1-year momentum", "vol_21": "recent volatility", "vol_trend": "volatility trend", "rsi_14": "RSI",
    "macd_hist": "MACD", "boll_z": "Bollinger position", "adx_14": "trend strength (ADX)", "stoch_k": "Stochastic",
    "from_high": "distance from 1-year high", "volume_trend": "volume trend", "mkt_ret_21": "market's 1-month move",
    "mkt_ret_126": "market's 6-month move", "mkt_vol_21": "market volatility", "rel_63": "strength against the market",
}


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    path = MODEL_DIR / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else {}


def score(x, model):
    """Probability of a rise, plus how much each input pushed it up or down."""
    push = (np.asarray(x) - model["mean"]) / model["std"] * model["coef"]
    return 1 / (1 + math.exp(-(model["intercept"] + push.sum()))), push


def price_range(x, model):
    """Likely lowest and highest move over the horizon (80% range)."""
    f = dict(zip(model["features"], x))
    v21 = max(f["vol_21"], 1e-4)
    inputs = np.log([v21, v21 / max(f["vol_trend"], 0.05), max(f["mkt_vol_21"], 1e-4)])
    size = math.exp(float(inputs @ np.array(model["range"]["coef"])) + model["range"]["intercept"])
    return math.expm1(model["range"]["q10"] * size), math.expm1(model["range"]["q90"] * size)


def predict(ticker: str) -> dict:
    where = market.market_of(ticker)
    if where is None:
        return {"ticker": ticker, "covered": False, "reason": "The model covers Indian and US shares only."}
    df = market.daily(ticker, "2y")
    if len(df) <= 252:
        return {"ticker": ticker, "covered": False,
                "reason": f"The model needs a year of prices. {ticker} has {len(df)} trading days so far."}
    idx = market.daily(INDEX[where], "2y").Close.copy()
    # Compare by calendar day: exchanges in one market can carry different time stamps.
    idx.index = idx.index.tz_localize(None).normalize()
    days = df.index.tz_localize(None).normalize()
    idx = idx[~idx.index.duplicated()].reindex(days, method="ffill").bfill()
    x = engine.features(df.High, df.Low, df.Close, df.Volume, idx)[-1]
    if not np.isfinite(x).all():
        return {"ticker": ticker, "covered": False, "reason": "Some of the price history is missing."}

    model, metrics = load("model"), load("track_record")["metrics"]
    p, push = score(x, model)
    lo, hi = price_range(x, model)
    price = float(df.Close.iloc[-1])
    order = np.argsort(-np.abs(push))[:4]
    edge = "none"
    if metrics["direction_edge"] and abs(p - model["base"]) >= 0.03:
        edge = "up" if p > model["base"] else "down"
    return {
        "ticker": ticker, "covered": True, "horizon_days": model["horizon_days"],
        "as_of": df.index[-1].strftime("%Y-%m-%d"), "price": round(price, 2),
        "prob_up": round(p, 3), "usual_up": round(model["base"], 3), "edge": edge,
        "range": {"low": round(price * (1 + lo), 2), "high": round(price * (1 + hi), 2),
                  "low_pct": round(lo * 100, 1), "high_pct": round(hi * 100, 1),
                  "held_in_testing": round(metrics["range"]["inside"], 3)},
        "drivers": [{"name": PLAIN[model["features"][i]], "direction": "up" if push[i] > 0 else "down",
                     "weight": round(abs(float(push[i])), 3)} for i in order],
        "trained_through": model["trained_through"], "engine": engine.BACKEND,
    }


def verdict_backtest(ticker: str, cost=0.002) -> dict:
    """What following the app's BUY/SELL verdict would have done on this stock."""
    df = market.daily(ticker, "5y")
    if len(df) < 250:
        raise ValueError(f"{ticker} needs about a year of prices for a backtest.")
    rule = np.nan_to_num(engine.rule_score(df.High, df.Low, df.Close, df.Volume))
    start = 125  # first day the verdict exists
    part = df.iloc[start:]
    res = {"verdict": engine.backtest(part.Open, part.Close, rule[start:], cost),
           "hold": engine.backtest(part.Open, part.Close, np.ones(len(part)), cost)}
    keep = np.unique(np.linspace(0, len(part) - 1, min(len(part), 160)).astype(int))
    out = {"ticker": ticker, "cost": cost, "dates": [part.index[i].strftime("%Y-%m-%d") for i in keep]}
    for k, r in res.items():
        out[k] = {m: round(float(r[m]), 4) for m in ("cagr", "sharpe", "max_drawdown", "exposure")}
        out[k] |= {"trades": int(r["trades"]), "equity": [round(float(r["equity"][i]), 4) for i in keep]}
    return out
