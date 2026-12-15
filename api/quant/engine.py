"""Uses the C++ engine when it is installed, otherwise the Python version."""
import numpy as np

from . import pyengine
from .pyengine import FEATURES

try:
    import quant_engine as _cpp
    BACKEND = "C++"
except ImportError:
    _cpp = None
    BACKEND = "Python"


def _arrays(xs):
    return [np.ascontiguousarray(np.asarray(x, dtype=np.float64)) for x in xs]


def features(high, low, close, volume, index_close):
    a = _arrays((high, low, close, volume, index_close))
    return _cpp.features(*a) if _cpp else pyengine.features(*a)


def rule_score(high, low, close, volume):
    a = _arrays((high, low, close, volume))
    return _cpp.rule_score(*a) if _cpp else pyengine.rule_score(*a)


def backtest(open_, close, signal, cost=0.001):
    a = _arrays((open_, close, signal))
    return _cpp.backtest(*a, cost) if _cpp else pyengine.backtest(*a, cost)
