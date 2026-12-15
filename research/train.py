"""Trains the model, tests it on 2020 onward, and writes the files the app reads.

    python -m research.train

The rules below were fixed before looking at any 2020+ result:
  * model type chosen on 2017-2019 only (research/choose_model.py)
  * refit each January on rows whose outcome was already known
  * "hold" for the model = probability above the long-run rate of rises
  * trades at the next day's open, 0.2% cost per buy or sell
"""
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from api.quant import engine
from research.data import load, market_of
from research.dataset import HORIZON, build, walk_forward

FIRST, LAST = 2020, 2026
COST = 0.002
OUT = Path(__file__).parents[1] / "api" / "model"
F = engine.FEATURES


def make_model():
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.01, max_iter=500))


# ---------- Range model: how far is the price likely to move? ----------
def range_inputs(d):
    v21 = d.vol_21.clip(lower=1e-4)
    return np.log(np.column_stack([v21, v21 / d.vol_trend.clip(lower=0.05), d.mkt_vol_21.clip(lower=1e-4)]))


def fit_range(train):
    """Predict the size of the move, then read off the 10% and 90% points of what
    actually happened relative to that size."""
    move = np.log1p(train.future).to_numpy()
    x = range_inputs(train)
    reg = LinearRegression().fit(x, np.log(np.abs(move) + 1e-3))
    z = move / np.exp(reg.predict(x))
    return dict(coef=reg.coef_.tolist(), intercept=float(reg.intercept_),
                q10=float(np.quantile(z, 0.1)), q90=float(np.quantile(z, 0.9)))


def predict_range(m, d):
    size = np.exp(range_inputs(d) @ np.array(m["coef"]) + m["intercept"])
    return np.expm1(m["q10"] * size), np.expm1(m["q90"] * size)


def add_ranges(d, r):
    parts = []
    for year, g in r.groupby(r.date.dt.year):
        train = d[d.known_on < pd.Timestamp(year, 1, 1)]
        g = g.copy()
        g["lo"], g["hi"] = predict_range(fit_range(train), g)
        move = np.log1p(train.future)
        g["flat_lo"], g["flat_hi"] = np.expm1(move.quantile(0.1)), np.expm1(move.quantile(0.9))
        parts.append(g)
    return pd.concat(parts, ignore_index=True)


# ---------- Scoring ----------
def month_bootstrap(r, stat, n=1000):
    """95% range from resampling whole months: days inside a month are not independent."""
    rng = np.random.default_rng(0)
    groups = [g for _, g in r.groupby(r.date.dt.to_period("M"))]
    vals = [stat(pd.concat([groups[i] for i in rng.integers(0, len(groups), len(groups))])) for _ in range(n)]
    return [float(x) for x in np.quantile(vals, [0.025, 0.975])]


def strategies(r):
    """Equal money in every stock; each strategy is in the stock or in cash."""
    prices, curves = load(), {"model": {}, "verdict": {}, "hold": {}}
    trades = {k: 0 for k in curves}
    for t, g in r.groupby("ticker"):
        df = prices[t].loc[g.date.min():g.date.max()]
        p = g.set_index("date").reindex(df.index)
        signals = {"model": (p.p > p.base).astype(float), "verdict": (p.rule > 0).astype(float),
                   "hold": pd.Series(1.0, df.index)}
        for k, s in signals.items():
            b = engine.backtest(df.Open, df.Close, s, COST)
            curves[k][t] = pd.Series(b["equity"], df.index).pct_change()
            trades[k] += b["trades"]
    out, series = {}, {}
    for k, v in curves.items():
        daily = pd.DataFrame(v).mean(axis=1).fillna(0)
        eq = (1 + daily).cumprod()
        years = (eq.index[-1] - eq.index[0]).days / 365.25
        out[k] = dict(cagr=float(eq.iloc[-1] ** (1 / years) - 1), vol=float(daily.std() * 252 ** .5),
                      sharpe=float(daily.mean() / daily.std() * 252 ** .5),
                      max_drawdown=float((eq / eq.cummax() - 1).min()),
                      trades_per_stock_year=trades[k] / len(v) / years)
        series[k] = eq.resample("W-FRI").last().ffill()
    s = pd.DataFrame(series)
    return out, dict(dates=[x.strftime("%Y-%m-%d") for x in s.index], **{k: s[k].round(4).tolist() for k in s})


def main():
    d = build()
    r = add_ranges(d, walk_forward(d, make_model, FIRST, LAST))
    auc = lambda x: roc_auc_score(x.up, x.p)
    auc_range = month_bootstrap(r, auc)
    inside = (r.future >= r.lo) & (r.future <= r.hi)
    flat = (r.future >= r.flat_lo) & (r.future <= r.flat_hi)
    calm = pd.qcut(r.vol_21, 3, labels=["calm", "normal", "wild"])
    buy, sell = r[r.rule > 0], r[r.rule < 0]
    strat, curves = strategies(r)

    metrics = dict(
        period=[str(r.date.min().date()), str(r.date.max().date())], stocks=int(r.ticker.nunique()),
        predictions=len(r), horizon_days=HORIZON, cost=COST,
        any_day_up=float(r.up.mean()),
        model=dict(auc=float(auc(r)), auc_range=auc_range, accuracy=float(((r.p > 0.5) == r.up).mean()),
                   log_loss=float(log_loss(r.up, r.p)), base_log_loss=float(log_loss(r.up, r.base)),
                   brier=float(brier_score_loss(r.up, r.p))),
        direction_edge=bool(auc_range[0] > 0.5 and log_loss(r.up, r.p) < log_loss(r.up, r.base)),
        verdict=dict(buy_up=float(buy.up.mean()), buy_n=len(buy), sell_up=float(sell.up.mean()), sell_n=len(sell),
                     buy_avg=float(buy.future.mean()), sell_avg=float(sell.future.mean()),
                     any_avg=float(r.future.mean())),
        range=dict(target=0.8, inside=float(inside.mean()), inside_range=month_bootstrap(r.assign(i=inside), lambda x: x.i.mean()),
                   width=float((r.hi - r.lo).mean()),
                   by_market={m: float(inside[r.ticker.map(market_of) == m].mean()) for m in ("IN", "US")},
                   by_volatility={k: float(inside[calm == k].mean()) for k in ("calm", "normal", "wild")},
                   fixed_range_by_volatility={k: float(flat[calm == k].mean()) for k in ("calm", "normal", "wild")}),
        calibration=[dict(said=float(g.p.mean()), happened=float(g.up.mean()), n=len(g))
                     for _, g in r.groupby(pd.qcut(r.p, 5), observed=True)],
        strategies=strat)

    # Every 10th trading day, so the listed predictions do not overlap.
    days = np.sort(r.date.unique())[::HORIZON]
    shown = r[r.date.isin(days)]
    record = {t: [[x.date.strftime("%Y-%m-%d"), round(x.close, 2), round(x.p, 3), round(x.lo, 4), round(x.hi, 4),
                   round(x.future, 4), int(np.sign(x.rule))] for x in g.itertuples()]
              for t, g in shown.groupby("ticker")}

    known = d[d.future.notna()]
    pipe = make_model().fit(known[F].to_numpy(), known.future > 0)
    scale, reg = pipe[0], pipe[1]
    model = dict(created=str(date.today()), trained_through=str(known.known_on.max().date()), horizon_days=HORIZON,
                 features=F, mean=scale.mean_.tolist(), std=scale.scale_.tolist(), coef=reg.coef_[0].tolist(),
                 intercept=float(reg.intercept_[0]), base=float((known.future > 0).mean()), range=fit_range(known),
                 check=dict(x=known[F].iloc[-1].tolist(), p=float(pipe.predict_proba(known[F].tail(1).to_numpy())[0, 1])))
    OUT.mkdir(exist_ok=True)
    (OUT / "model.json").write_text(json.dumps(model, indent=1))
    (OUT / "track_record.json").write_text(json.dumps(dict(metrics=metrics, curves=curves, record=record), separators=(",", ":")))
    print(json.dumps(metrics, indent=1))


if __name__ == "__main__":
    main()
