"""Plain Python/pandas version of the C++ engine.

Two jobs: it is the reference the C++ code is tested against, and it keeps the
server working on hosts that cannot compile C++.
"""
import math

import numpy as np
import pandas as pd

FEATURES = [
    "ret_5", "ret_21", "ret_63", "ret_126", "mom_12_1", "vol_21", "vol_trend", "rsi_14",
    "macd_hist", "boll_z", "adx_14", "stoch_k", "from_high", "volume_trend",
    "mkt_ret_21", "mkt_ret_126", "mkt_vol_21", "rel_63",
]


def _rsi(c, n=14):
    d = c.diff()
    gain = d.clip(lower=0).rolling(n).mean()
    loss = (-d.clip(upper=0)).rolling(n).mean()
    total = gain + loss
    return (100 * gain / total).where(total > 0, 50.0).where(total.notna())


def _macd(c):
    line = c.ewm(span=12).mean() - c.ewm(span=26).mean()
    signal = line.ewm(span=9).mean()
    return line, signal


def _adx(h, l, c, n=14):
    pc = c.shift()
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    up, down = h.diff(), -l.diff()
    plus = up.where((up > 0) & (up >= down), 0.0).where(up.notna())
    minus = down.where((down > 0) & (down >= up), 0.0).where(down.notna())
    atr = tr.rolling(n).mean()
    dp, dm = 100 * plus.rolling(n).mean() / atr, 100 * minus.rolling(n).mean() / atr
    total = dp + dm
    dx = (100 * (dp - dm).abs() / total).where(total > 0, 0.0).where(atr.notna() & up.notna())
    return dx.rolling(n).mean(), dp, dm


def _stoch(h, l, c, n=14):
    lo, hi = l.rolling(n).min(), h.rolling(n).max()
    rng = hi - lo
    return (100 * (c - lo) / rng).where(rng > 0, 50.0).where(rng.notna())


def features(h, l, c, v, idx):
    """One row per day. Each row uses that day and earlier only. Rows without
    enough history are NaN."""
    h, l, c, v, idx = (pd.Series(np.asarray(x, dtype=float)) for x in (h, l, c, v, idx))
    r, m = c.pct_change(), idx.pct_change()
    vol21, vol126 = r.rolling(21).std(), r.rolling(126).std()
    line, signal = _macd(c)
    sd20 = c.rolling(20).std()
    z = ((c - c.rolling(20).mean()) / sd20).where(sd20 > 0, 0.0).where(sd20.notna())
    v63 = v.rolling(63).mean()
    cols = [
        c / c.shift(5) - 1, c / c.shift(21) - 1, c / c.shift(63) - 1, c / c.shift(126) - 1,
        c.shift(21) / c.shift(252) - 1, vol21, (vol21 / vol126).where(vol126 > 0, 1.0),
        _rsi(c), (line - signal) / c, z, _adx(h, l, c)[0], _stoch(h, l, c),
        c / h.rolling(252).max() - 1, (v.rolling(5).mean() / v63).where(v63 > 0, 1.0),
        idx / idx.shift(21) - 1, idx / idx.shift(126) - 1, m.rolling(21).std(),
        (c / c.shift(63)) - (idx / idx.shift(63)),
    ]
    out = np.column_stack([x.to_numpy() for x in cols])
    out[:252] = np.nan
    return out


def rule_score(h, l, c, v):
    """Bull points minus bear points of the app's original verdict, per day.
    Company fundamentals are left out: their past values are not available."""
    h, l, c, v = (pd.Series(np.asarray(x, dtype=float)) for x in (h, l, c, v))
    rsi, k = _rsi(c), _stoch(h, l, c)
    line, signal = _macd(c)
    adx, dp, dm = _adx(h, l, c)
    ma20, ma50, sd = c.rolling(20).mean(), c.rolling(50).mean(), c.rolling(20).std()
    tp = (h + l + c) / 3
    vwap = (tp * v).rolling(125).sum() / v.rolling(125).sum()
    up, spike = line > signal, v > 1.5 * v.rolling(20).mean()
    b = lambda cond: cond.astype(int)
    s = 2 * b(rsi < 30) - 2 * b(rsi > 70) + 2 * (2 * b(up) - 1)
    s += 2 * b((c > ma20) & (ma20 > ma50)) - 2 * b((c < ma20) & (ma20 < ma50))
    s += b(c < ma20 - 2 * sd) - b(c > ma20 + 2 * sd) + b(k < 20) - b(k > 80)
    s += b((adx > 25) & (dp > dm)) - b((adx > 25) & (dm > dp))
    s += 2 * b(c > vwap) - 1 + b(spike & up) - b(spike & ~up)
    out = s.to_numpy(dtype=float)
    out[:125] = np.nan
    return out


def backtest(o, c, signal, cost):
    """Long or cash. signal[t] is known after the close of day t, so the trade
    happens at the next day's open. cost is charged on each buy and each sell."""
    o, c, signal = (np.asarray(x, dtype=float) for x in (o, c, signal))
    n = len(c)
    eq, held, trades, days_in = 1.0, 0.0, 0, 0
    equity, peak, worst = np.ones(n), 1.0, 0.0
    total = total_sq = 0.0
    for d in range(1, n):
        start = eq
        eq *= 1 + held * (o[d] / c[d - 1] - 1)
        want = 1.0 if signal[d - 1] > 0 else 0.0
        if want != held:
            eq *= 1 - cost
            trades += 1
            held = want
        eq *= 1 + held * (c[d] / o[d] - 1)
        days_in += held > 0
        equity[d] = eq
        peak = max(peak, eq)
        worst = min(worst, eq / peak - 1)
        r = eq / start - 1
        total += r
        total_sq += r * r
    m = n - 1
    if m < 2:
        return dict(equity=equity, cagr=0.0, vol=0.0, sharpe=0.0, max_drawdown=0.0, trades=0, exposure=0.0)
    mean = total / m
    sd = math.sqrt(max(0.0, (total_sq - m * mean * mean) / (m - 1)))
    return dict(equity=equity, cagr=eq ** (252 / m) - 1, vol=sd * math.sqrt(252),
                sharpe=mean / sd * math.sqrt(252) if sd > 0 else 0.0,
                max_drawdown=worst, trades=trades, exposure=days_in / m)
