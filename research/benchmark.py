"""Times the C++ engine against the Python version on real prices.

    python -m research.benchmark
"""
import json
import platform
import time

import numpy as np
import quant_engine as cpp

from api.quant import pyengine
from research.data import INDEX, load, market_of
from research.train import OUT


def best(f, repeats):
    times = []
    for _ in range(repeats):
        t = time.perf_counter()
        f()
        times.append(time.perf_counter() - t)
    return min(times) * 1000


def main():
    prices, jobs = load(), []
    for t, df in prices.items():
        if t in INDEX.values():
            continue
        idx = prices[INDEX[market_of(t)]].Close.reindex(df.index, method="ffill").bfill()
        jobs.append([np.ascontiguousarray(x, dtype=float) for x in (df.Open, df.High, df.Low, df.Close, df.Volume, idx)])
    signals = [np.nan_to_num(pyengine.rule_score(h, l, c, v)) for _, h, l, c, v, _ in jobs]

    def run(e):
        return {
            "Indicators and model inputs": lambda: [e.features(h, l, c, v, i) for _, h, l, c, v, i in jobs],
            "Original verdict, every day": lambda: [e.rule_score(h, l, c, v) for _, h, l, c, v, _ in jobs],
            "Backtest": lambda: [e.backtest(o, c, s, 0.002) for (o, _, _, c, _, _), s in zip(jobs, signals)],
        }

    rows = []
    for (name, a), b in zip(run(cpp).items(), run(pyengine).values()):
        c, p = best(a, 10), best(b, 3)
        rows.append(dict(task=name, cpp_ms=round(c, 2), python_ms=round(p, 1), speedup=round(p / c, 1)))
        print(rows[-1])
    out = dict(stocks=len(jobs), days=sum(len(j[0]) for j in jobs), rows=rows,
               machine=f"{platform.system()} {platform.machine()}, one thread", compared_with="pandas/numpy version of the same code")
    (OUT / "benchmark.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
