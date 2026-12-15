"""Turns prices into (features, did it rise?) rows, and does walk-forward testing."""
import numpy as np
import pandas as pd

from api.quant import engine
from research.data import INDEX, load, market_of

HORIZON = 10  # trading days


def build() -> pd.DataFrame:
    prices, rows = load(), []
    for t, df in prices.items():
        if t in INDEX.values():
            continue
        idx = prices[INDEX[market_of(t)]].Close.reindex(df.index, method="ffill").bfill()
        x = engine.features(df.High, df.Low, df.Close, df.Volume, idx)
        out = pd.DataFrame(x, index=df.index, columns=engine.FEATURES)
        out["future"] = df.Close.shift(-HORIZON) / df.Close - 1
        # The day the outcome becomes known; used to keep training data clean.
        out["known_on"] = df.index.to_series().shift(-HORIZON)
        out["ticker"], out["close"] = t, df.Close
        out["rule"] = engine.rule_score(df.High, df.Low, df.Close, df.Volume)
        rows.append(out.iloc[252:])
    d = pd.concat(rows).replace([np.inf, -np.inf], np.nan)
    d = d.dropna(subset=engine.FEATURES + ["rule"])
    return d.rename_axis("date").reset_index().sort_values(["date", "ticker"], ignore_index=True)


def walk_forward(d, make_model, first_year, last_year) -> pd.DataFrame:
    """For each year: train only on rows whose outcome was known before 1 January,
    then predict that year."""
    out = []
    for year in range(first_year, last_year + 1):
        start, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1)
        train = d[d.known_on < start]
        test = d[(d.date >= start) & (d.date < end) & d.future.notna()].copy()
        model = make_model().fit(train[engine.FEATURES].to_numpy(), train.future > 0)
        test["p"] = model.predict_proba(test[engine.FEATURES].to_numpy())[:, 1]
        test["base"] = (train.future > 0).mean()
        out.append(test)
    r = pd.concat(out, ignore_index=True)
    r["up"] = r.future > 0
    return r
