"""Records today's predictions before the outcome exists, then scores the old ones.

    python -m research.live <folder>

GitHub runs this after each trading day (.github/workflows/live-record.yml) and commits
the folder to the `live-record` branch, so every prediction has a public timestamp.

Rules, fixed before the first prediction:
  * what is saved is what the app shows, rounding included
  * only the latest finished trading day is recorded; missed days are never filled in later
  * saved predictions are never changed; results go in a separate file
  * a prediction is scored at the close 10 trading days later
"""
import csv
import hashlib
import json
import re
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import numpy as np

from api.quant import engine, market
from api.quant import predict as qp
from research.data import TICKERS, market_of

PREDICTIONS = ["as_of", "ticker", "price", "prob_up", "low_pct", "high_pct", "verdict", "model", "recorded_at"]
RESULTS = ["as_of", "ticker", "scored_on", "move_pct", "up", "inside"]
CLOSED_BY = {"IN": time(10, 15), "US": time(21, 15)}  # UTC, safely after the close all year
MAX_AGE = timedelta(days=5)  # older than this means a stale feed, not a long weekend


def session_over(day: str, ticker: str, now: datetime) -> bool:
    closed = datetime.combine(datetime.fromisoformat(day).date(), CLOSED_BY[market_of(ticker)], timezone.utc)
    return now >= closed


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf8") as f:
        return list(csv.DictReader(f))


def append(path: Path, columns, rows):
    new = not path.exists()
    with path.open("a", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, columns, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerows(rows)


def new_predictions(tickers, seen, now):
    """Returns (rows to add, stocks that could not be predicted)."""
    model = hashlib.sha256((qp.MODEL_DIR / "model.json").read_text(encoding="utf8").encode()).hexdigest()[:12]
    rows, failed = [], []
    for t in tickers:
        try:
            p = qp.predict(t)
            if not p["covered"]:
                raise ValueError(p["reason"])
            age = now - datetime.fromisoformat(p["as_of"]).replace(tzinfo=timezone.utc)
            if age > MAX_AGE:
                raise ValueError(f"latest price is from {p['as_of']}")
            if (p["as_of"], t) in seen or not session_over(p["as_of"], t, now):
                continue
            df = market.daily(t, "2y")
            rule = engine.rule_score(df.High, df.Low, df.Close, df.Volume)[-1]
            rows.append(dict(as_of=p["as_of"], ticker=t, price=p["price"], prob_up=p["prob_up"],
                             low_pct=p["range"]["low_pct"], high_pct=p["range"]["high_pct"],
                             verdict=int(np.sign(rule)), model=model, recorded_at=now.strftime("%Y-%m-%dT%H:%MZ")))
        except Exception as e:
            failed.append(f"{t}: {e}")
    return rows, failed


def new_results(predictions, scored, now):
    horizon, rows = qp.load("model")["horizon_days"], []
    for p in predictions:
        if (p["as_of"], p["ticker"]) in scored:
            continue
        try:
            close = market.daily(p["ticker"], "2y").Close
        except ValueError:
            continue  # try again tomorrow
        days = [d.strftime("%Y-%m-%d") for d in close.index]
        if p["as_of"] not in days:
            continue
        start = days.index(p["as_of"])
        end = start + horizon
        if end >= len(days) or not session_over(days[end], p["ticker"], now):
            continue
        # Both prices come from today's download, so later splits and dividends cancel out.
        move = float(close.iloc[end] / close.iloc[start] - 1) * 100
        rows.append(dict(as_of=p["as_of"], ticker=p["ticker"], scored_on=days[end], move_pct=round(move, 2),
                         up=int(move > 0), inside=int(float(p["low_pct"]) <= move <= float(p["high_pct"]))))
    return rows


def summary(predictions, results, now):
    made = {(p["as_of"], p["ticker"]): p for p in predictions}
    out = dict(updated=now.strftime("%Y-%m-%dT%H:%MZ"), predictions=len(predictions), scored=len(results),
               days=len({p["as_of"] for p in predictions}), stocks=len({p["ticker"] for p in predictions}),
               first_day=min((p["as_of"] for p in predictions), default=None),
               last_day=max((p["as_of"] for p in predictions), default=None),
               horizon_days=qp.load("model")["horizon_days"])
    if results:
        up = [int(r["up"]) for r in results]
        said = [float(made[r["as_of"], r["ticker"]]["prob_up"]) > 0.5 for r in results]
        out |= dict(inside=float(np.mean([int(r["inside"]) for r in results])), up=float(np.mean(up)),
                    correct=float(np.mean([a == bool(b) for a, b in zip(said, up)])),
                    recent=[{**{k: made[r["as_of"], r["ticker"]][k] for k in ("as_of", "ticker", "low_pct", "high_pct")},
                             "move_pct": r["move_pct"], "inside": int(r["inside"])} for r in results[-20:]][::-1])
    return out


def searchable():
    """Every stock offered in the app's search box, plus the recorded ones."""
    text = (Path(__file__).parents[1] / "frontend" / "app.js").read_text(encoding="utf8")
    return sorted(set(TICKERS) | set(re.findall(r'"[^"\n]+"\s*:\s*"([A-Z0-9][A-Z0-9&.-]*)"', text)))


def companies(old, now):
    """Company details for the live server, which Yahoo does not send them to. Refreshed weekly."""
    out, today = dict(old), now.strftime("%Y-%m-%d")
    stale = (now - timedelta(days=6)).strftime("%Y-%m-%d")
    for t in searchable():
        if out.get(t, {}).get("as_of", "") > stale:
            continue
        info = market.yahoo_company(t)
        if info:
            out[t] = {**info, "as_of": today}
    return out


def main(folder):
    folder, now = Path(folder), datetime.now(timezone.utc)
    folder.mkdir(exist_ok=True)
    made, done = read(folder / "predictions.csv"), read(folder / "results.csv")

    rows, failed = new_predictions(TICKERS, {(p["as_of"], p["ticker"]) for p in made}, now)
    append(folder / "predictions.csv", PREDICTIONS, rows)
    results = new_results(made, {(r["as_of"], r["ticker"]) for r in done}, now)
    append(folder / "results.csv", RESULTS, results)
    made, done = read(folder / "predictions.csv"), read(folder / "results.csv")
    (folder / "summary.json").write_text(json.dumps(summary(made, done, now), indent=1), encoding="utf8")

    path = folder / "companies.json"
    details = companies(json.loads(path.read_text(encoding="utf8")) if path.exists() else {}, now)
    path.write_text(json.dumps(details, indent=0, sort_keys=True), encoding="utf8")

    print(f"{len(rows)} predictions added, {len(results)} scored, {len(failed)} failed, {len(details)} companies")
    print("\n".join(failed))
    return len(failed) <= len(TICKERS) // 2


if __name__ == "__main__":
    ok = main(sys.argv[1])
    if not ok:
        print("More than half of the stocks failed.")
    sys.exit(0 if ok else 1)
