import numpy as np
import pandas as pd
import pytest

from app.services import analytics


def _series(values):
    return pd.Series(values, index=pd.bdate_range("2024-01-01", periods=len(values)).date)


def test_max_drawdown():
    assert analytics.max_drawdown(_series([100, 120, 60, 90])) == pytest.approx(-0.5)


def test_metrics_constant_growth():
    close = _series(100 * 1.001 ** np.arange(253))
    m = analytics.compute_metrics(close)
    assert m["period_return"] == pytest.approx(1.001**252 - 1)
    assert m["annualized_volatility"] == pytest.approx(0, abs=1e-9)
    assert m["max_drawdown"] == 0


def test_beta_of_self_is_one():
    rng = np.random.default_rng(0)
    close = _series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 200))))
    assert analytics.compute_metrics(close, benchmark=close)["beta"] == pytest.approx(1.0)


def test_rsi_bounds_and_uptrend():
    r = analytics.rsi(_series(np.arange(1, 50, dtype=float))).dropna()
    assert (r == 100).all()
    rng = np.random.default_rng(1)
    r2 = analytics.rsi(_series(100 + np.cumsum(rng.normal(0, 1, 300)))).dropna()
    assert r2.between(0, 100).all()


def test_compare_correlation():
    a = _series(np.linspace(100, 200, 50))
    records, corr = analytics.compare({"A": a, "B": a * 2})
    assert records[0]["A"] == 100 and records[0]["B"] == 100
    assert corr["A"]["B"] == pytest.approx(1.0)
