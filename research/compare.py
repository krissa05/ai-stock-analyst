"""Compares the live model with tree models, market indexes and random trading.

    python -m research.compare

Written after the 2020+ results of the live model were known, so for the tree models
2020+ is not a fully fresh test. To limit the damage: one setting per model, chosen
before running, no tuning, and both periods are reported whatever they show.
"""
import json

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import log_loss, roc_auc_score
from xgboost import XGBClassifier

from api.quant import engine
from research.data import INDEX, load, market_of
from research.dataset import build, walk_forward
from research.train import COST, F, FIRST, LAST, OUT, make_model, month_bootstrap, strategies

MODELS = {
    "logistic": ("Logistic regression (live)", make_model),
    "xgboost": ("XGBoost", lambda: XGBClassifier(
        n_estimators=150, max_depth=3, learning_rate=0.03, subsample=0.7, colsample_bytree=0.7,
        min_child_weight=300, reg_lambda=10, random_state=0, n_jobs=-1)),
    "forest": ("Random Forest", lambda: RandomForestClassifier(
        n_estimators=300, max_depth=6, min_samples_leaf=300, max_features="sqrt", random_state=0, n_jobs=-1)),
}
RANDOM_RUNS = 500


def auc(x):
    return roc_auc_score(x.up, x.p)


def score(r, trade):
    out = dict(auc=float(auc(r)), auc_range=month_bootstrap(r[["date", "up", "p"]], auc, 500),
               accuracy=float(((r.p > 0.5) == r.up).mean()), always_up=float(r.up.mean()),
               log_loss=float(log_loss(r.up, r.p)), base_log_loss=float(log_loss(r.up, r.base)))
    if trade:
        out["strategy"] = strategies(r)[0]["model"]
    return out


def yearly(daily):
    """Return a year, volatility, Sharpe and worst fall of a daily return series."""
    eq = (1 + daily).cumprod()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    return dict(cagr=float(eq.iloc[-1] ** (1 / years) - 1), vol=float(daily.std() * 252 ** .5),
                sharpe=float(daily.mean() / daily.std() * 252 ** .5),
                max_drawdown=float((eq / eq.cummax() - 1).min()))


def index_returns(r):
    """NIFTY 50 and S&P 500 held over the test period. Price only, no dividends."""
    prices, out, daily = load(), {}, {}
    for market, name in (("IN", "NIFTY 50"), ("US", "S&P 500")):
        c = prices[INDEX[market]].Close.loc[r.date.min():r.date.max()]
        daily[market] = c.pct_change()
        out[name] = yearly(daily[market].fillna(0))
    share = (r.drop_duplicates("ticker").ticker.map(market_of) == "IN").mean()
    both = pd.DataFrame(daily).fillna(0)
    out["Both, in the same mix as the shares"] = yearly(share * both.IN + (1 - share) * both.US)
    return out


def random_positions(n, hold_share, switches, rng):
    """Random in/out positions with about the same time in the market and number of trades."""
    half = max(switches / 2, 0.5)
    leave, enter = min(1, half / max(1, hold_share * n)), min(1, half / max(1, (1 - hold_share) * n))
    draw, held, out = rng.random(n), rng.random() < hold_share, np.empty(n)
    for i in range(n):
        if draw[i] < (leave if held else enter):
            held = not held
        out[i] = held
    return out


def random_trading(r):
    """How good is the model's timing next to dice with the same habits?"""
    prices, rng = load(), np.random.default_rng(0)
    stocks = []
    for t, g in r.groupby("ticker"):
        df = prices[t].loc[g.date.min():g.date.max()]
        p = g.set_index("date").reindex(df.index)
        s = (p.p > p.base).astype(float).to_numpy()
        stocks.append((df, s.mean(), int(np.abs(np.diff(s)).sum())))
    cagr, sharpe = [], []
    for _ in range(RANDOM_RUNS):
        curves = {}
        for i, (df, share, switches) in enumerate(stocks):
            b = engine.backtest(df.Open, df.Close, random_positions(len(df), share, switches, rng), COST)
            curves[i] = pd.Series(b["equity"], df.index).pct_change()
        y = yearly(pd.DataFrame(curves).mean(axis=1).fillna(0))
        cagr.append(y["cagr"])
        sharpe.append(y["sharpe"])
    model = strategies(r)[0]["model"]
    return dict(runs=RANDOM_RUNS, cagr_mean=float(np.mean(cagr)),
                cagr_range=[float(x) for x in np.quantile(cagr, [0.025, 0.975])],
                sharpe_mean=float(np.mean(sharpe)),
                sharpe_range=[float(x) for x in np.quantile(sharpe, [0.025, 0.975])],
                model_beats=float(np.mean(np.array(cagr) < model["cagr"])))


def importance(d, repeats=5):
    """Shuffle one input at a time on unseen days. How much worse does the live model rank them?"""
    rng, parts = np.random.default_rng(0), []
    shuffled = {f: [] for f in F}
    for year in range(FIRST, LAST + 1):
        start, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1)
        train = d[d.known_on < start]
        test = d[(d.date >= start) & (d.date < end) & d.future.notna()]
        m = make_model().fit(train[F].to_numpy(), train.future > 0)
        x = test[F].to_numpy()
        parts.append(pd.DataFrame(dict(date=test.date.to_numpy(), up=(test.future > 0).to_numpy(), p=m.predict_proba(x)[:, 1])))
        for j, f in enumerate(F):
            runs = []
            for _ in range(repeats):
                y = x.copy()
                y[:, j] = rng.permutation(y[:, j])
                runs.append(m.predict_proba(y)[:, 1])
            shuffled[f].append(np.column_stack(runs))
    r = pd.concat(parts, ignore_index=True)
    rows = []
    for f in F:
        s = np.vstack(shuffled[f])
        drops = [auc(r) - roc_auc_score(r.up, s[:, k]) for k in range(repeats)]
        one = r.assign(q=s[:, 0])
        low, high = month_bootstrap(one, lambda x: roc_auc_score(x.up, x.p) - roc_auc_score(x.up, x.q), 200)
        rows.append(dict(feature=f, auc_drop=float(np.mean(drops)), range=[low, high]))
    return sorted(rows, key=lambda x: -x["auc_drop"])


def main():
    d = build()
    out = dict(models={}, cost=COST, random_note="same time in the market and number of trades as the live model")
    for key, (name, make) in MODELS.items():
        early, late = walk_forward(d, make, 2017, 2019), walk_forward(d, make, FIRST, LAST)
        out["models"][key] = dict(name=name, choosing=score(early, False), holdout=score(late, True))
        print(name, json.dumps(out["models"][key], indent=1), flush=True)
        if key == "logistic":
            live = late
    out["indexes"] = index_returns(live)
    out["random"] = random_trading(live)
    print(json.dumps([out["indexes"], out["random"]], indent=1), flush=True)
    out["importance"] = importance(d)
    for x in out["importance"]:
        print(x)
    (OUT / "comparison.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
