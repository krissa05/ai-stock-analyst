import numpy as np
import pytest

from api.quant import pyengine

cpp = pytest.importorskip("quant_engine", reason="C++ engine not built")


def prices(n=1500, seed=1):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n)))
    o = c * np.exp(rng.normal(0, 0.005, n))
    h = np.maximum(o, c) * (1 + rng.uniform(0, 0.01, n))
    l = np.minimum(o, c) * (1 - rng.uniform(0, 0.01, n))
    v = rng.lognormal(14, 0.5, n)
    idx = 1000 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n)))
    return o, h, l, c, v, idx


@pytest.mark.parametrize("seed", range(5))
def test_cpp_matches_python(seed):
    o, h, l, c, v, idx = prices(seed=seed)
    np.testing.assert_allclose(cpp.features(h, l, c, v, idx), pyengine.features(h, l, c, v, idx), rtol=1e-7, atol=1e-9)
    score = pyengine.rule_score(h, l, c, v)
    np.testing.assert_array_equal(cpp.rule_score(h, l, c, v), score)
    a, b = cpp.backtest(o, c, score, 0.002), pyengine.backtest(o, c, score, 0.002)
    assert a.keys() == b.keys()
    for key in a:
        np.testing.assert_allclose(a[key], b[key], rtol=1e-9, atol=1e-12)


def test_future_prices_never_change_past_rows():
    _, h, l, c, v, idx = prices()
    cut = 900
    changed = [x.copy() for x in (h, l, c, v, idx)]
    for x in changed:
        x[cut:] *= 3
    np.testing.assert_array_equal(cpp.features(h, l, c, v, idx)[:cut], cpp.features(*changed)[:cut])
    np.testing.assert_array_equal(cpp.rule_score(h, l, c, v)[:cut], cpp.rule_score(*changed[:4])[:cut])


@pytest.mark.parametrize("bt", [cpp.backtest, pyengine.backtest])
def test_backtest_by_hand(bt):
    # Signal after day 0 -> buy at day 1 open (10), sell signal after day 2 -> sell at day 3 open (12).
    o = np.array([9.0, 10, 11, 12, 20])
    c = np.array([9.0, 11, 11.5, 13, 30])
    r = bt(o, c, np.array([1.0, 1, 0, 0, 0]), 0.01)
    assert r["equity"][-1] == pytest.approx(0.99 * 12 / 10 * 0.99)
    assert r["trades"] == 2
    assert r["exposure"] == pytest.approx(2 / 4)


def test_flat_prices_stay_finite():
    x = np.full(400, 50.0)
    f = cpp.features(x, x, x, x, x)
    assert np.isfinite(f[252:]).all() and np.isnan(f[:252]).all()
    np.testing.assert_allclose(f, pyengine.features(x, x, x, x, x), atol=1e-12)


def test_short_and_mismatched_input():
    x = np.full(10, 50.0)
    assert np.isnan(cpp.features(x, x, x, x, x)).all()
    with pytest.raises(ValueError):
        cpp.features(x, x, x[:5], x, x)
