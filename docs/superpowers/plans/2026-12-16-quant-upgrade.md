# Quant Upgrade Implementation Plan

**Goal:** Build the design in `docs/superpowers/specs/2026-12-16-quant-upgrade-design.md`.
**Architecture:** FastAPI app imports a pybind11 module `quant_engine`, with a numpy fallback. Research scripts train offline and write JSON artifacts the API reads. Vanilla JS frontend.
**Tech Stack:** C++17, pybind11, Python 3.12, FastAPI, scikit-learn (offline only), Chart.js.

## Global Constraints
- No existing feature removed; existing API response fields keep their names.
- Server works without the C++ module, without an LLM key, and without scikit-learn.
- Reported numbers come from artifacts, never typed by hand.

## Review Focus
- Yahoo returns nothing or one row for a valid ticker -> retry, then a clear error.
- Short-history stock -> "not enough history", not a made-up probability.
- LLM or headline text containing HTML -> shown as text, never run.
- Buying more than cash, zero or fractional quantity, selling more than held -> refused with a reason.
- Non-INR stock -> correct currency everywhere.

## Tasks
1. **Engine** `engine/` (`quant.hpp`, `bindings.cpp`, `setup.py`), `api/quant/engine.py`, `api/quant/pyengine.py`
   - `features(o,h,l,c,v) -> (n,k)`, `rule_score(h,l,c,v) -> (n,)`, `backtest(close, signal, cost) -> dict`, `predict(X) -> p`
   - Tests `tests/test_engine.py`: C++ equals the Python version to 1e-9; no look-ahead (changing future rows leaves past rows alone); backtest on a hand-worked series.
2. **Research** `research/train.py`, `research/benchmark.py` -> `api/model/{model,track_record,benchmark}.json`
   - Test: exported model reproduces scikit-learn probabilities to 1e-6.
3. **API** `api/quant/{market,predict,llm}.py`, routes `GET /api/predict/{t}`, `GET /api/track-record`, `GET /api/backtest/{t}`; cache and retry in `resolve_ticker`
   - Tests `tests/test_api.py` with fake price data.
4. **Frontend** `portfolio.js` (pure logic, `tests/portfolio.test.js`), `quant.js` (views), `quant.css`
5. **Ship** README, CI, `.env.example`, `render.yaml`; browser check of old and new features.
