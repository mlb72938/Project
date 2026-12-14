from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.services import analytics


def _series(values):
    return pd.Series(values, index=pd.bdate_range("2024-01-01", periods=len(values)).date)


def _ohlcv(n=300, seed=0):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    idx = pd.bdate_range("2024-01-01", periods=n).date
    return pd.DataFrame(
        {
            "open": close * (1 + rng.normal(0, 0.003, n)),
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": rng.integers(1000, 5000, n),
        },
        index=idx,
    )


def test_max_drawdown():
    assert analytics.max_drawdown(_series([100, 120, 60, 90])) == pytest.approx(-0.5)


def test_metrics_constant_growth():
    close = _series(100 * 1.001 ** np.arange(253))
    m = analytics.compute_metrics(close)
    assert m["period_return"] == pytest.approx(1.001**252 - 1)
    assert m["annualized_volatility"] == pytest.approx(0, abs=1e-9)
    assert m["max_drawdown"] == 0


def test_beta_of_self_is_one():
    close = _ohlcv()["close"]
    assert analytics.compute_metrics(close, benchmark=close)["beta"] == pytest.approx(1.0)


def test_sharpe_uses_arithmetic_mean():
    # +10%、−10% 交替：算術平均為 0，幾何報酬為負；夏普值的分子用算術平均
    rets = pd.Series([0.1, -0.1] * 50)
    assert analytics.sharpe_ratio(rets, 0.0) == pytest.approx(0, abs=1e-9)
    vol = rets.std(ddof=1) * np.sqrt(252)
    assert analytics.sharpe_ratio(rets, 0.02) == pytest.approx(-0.02 / vol)
    assert analytics.sharpe_ratio(pd.Series([0.0] * 10), 0.02) is None


def test_downside_deviation_counts_every_day():
    # 4 天中 1 天跌 2%：sqrt(0.02² / 4)，不是只除以下跌的 1 天
    rets = pd.Series([0.01, -0.02, 0.03, 0.0])
    assert analytics.downside_deviation(rets) == pytest.approx(0.01 * np.sqrt(252))
    expected = (rets.mean() * 252 - 0.015) / (0.01 * np.sqrt(252))
    assert analytics.sortino_ratio(rets, 0.015) == pytest.approx(expected)
    assert analytics.sortino_ratio(pd.Series([0.01, 0.02]), 0.0) is None


def test_rsi_bounds_and_uptrend():
    r = analytics.rsi(_series(np.arange(1, 50, dtype=float))).dropna()
    assert (r == 100).all()
    r2 = analytics.rsi(_ohlcv()["close"]).dropna()
    assert r2.between(0, 100).all()


def test_indicator_ranges():
    ind = analytics.indicators(_ohlcv()).dropna()
    assert len(ind) > 200
    assert ind["k"].between(0, 100).all() and ind["d"].between(0, 100).all()
    assert ind["willr14"].between(-100, 0).all()
    assert ind["mfi14"].between(0, 100).all()
    assert ind["adx14"].between(0, 100).all()
    assert (ind["atr14"] > 0).all()
    assert (ind["bb_upper"] >= ind["bb_lower"]).all()


def test_kd_uptrend_is_high():
    n = 60
    close = np.linspace(100, 160, n)
    df = pd.DataFrame(
        {"high": close + 1, "low": close - 1, "close": close},
        index=pd.bdate_range("2024-01-01", periods=n).date,
    )
    k, d = analytics.stochastic_kd(df.high, df.low, df.close)
    assert k.iloc[-1] > 80 and d.iloc[-1] > 80


def test_obv_direction():
    df = pd.DataFrame({"close": [1, 2, 3, 2.5], "volume": [10, 10, 10, 10]})
    obv = analytics.indicators(df)["obv"].tolist()
    assert obv == [0, 10, 20, 10]


def test_signals_run():
    assert isinstance(analytics.signals(analytics.indicators(_ohlcv())), list)


def test_compare_correlation():
    a = _series(np.linspace(100, 200, 50))
    records, corr = analytics.compare({"A": a, "B": a * 2})
    assert records[0]["A"] == 100 and records[0]["B"] == 100
    assert corr["A"]["B"] == pytest.approx(1.0)


def _lagged_markets(n=800):
    """兩個追蹤同一個因子的市場：TW 隔天才反應 US 當天的消息（收盤時間不同）"""
    rng = np.random.default_rng(3)
    news = rng.normal(0.0005, 0.01, n + 1)
    noise = rng.normal(0, 0.002, (2, n))
    us = _series(100 * np.cumprod(1 + news[1:] + noise[0]))
    tw = _series(50 * np.cumprod(1 + news[:-1] + noise[1]))
    return {"TW": tw, "US": us}


def test_correlation_across_trading_hours():
    closes = _lagged_markets()
    daily = pd.DataFrame(closes).pct_change().corr().loc["TW", "US"]
    assert abs(daily) < 0.15  # 日報酬看起來完全不相關
    _, corr = analytics.compare(closes)
    assert corr["TW"]["US"] > 0.7
    assert corr["TW"]["TW"] == 1.0


def test_portfolio_volatility_across_trading_hours():
    closes = _lagged_markets()
    vols = {s: analytics.compute_metrics(c)["annualized_volatility"] for s, c in closes.items()}
    vol, _ = analytics.portfolio_risk(closes, {"TW": 0.5, "US": 0.5})
    average = sum(vols.values()) / 2
    assert 0.92 * average < vol < average  # 幾乎是同一個標的，分散效果有限
    # 只持有一檔時，和個股頁的波動一致
    only, _ = analytics.portfolio_risk(closes, {"US": 1.0})
    assert only == pytest.approx(vols["US"])


def test_correlation_with_short_or_flat_history():
    short = {s: c.head(20) for s, c in _lagged_markets().items()}
    records, corr = analytics.compare(short)
    assert len(records) == 20 and corr == {}  # 畫面顯示「—」，不是 0
    assert analytics.portfolio_risk(short, {"TW": 0.5, "US": 0.5})[0] > 0
    # 價格完全不動的商品沒有相關係數，也不能讓組合波動變成 NaN
    flat = {**_lagged_markets(), "CASH": _series(np.full(800, 10.0))}
    _, corr = analytics.compare(flat)
    assert corr["CASH"] == {} and set(corr["US"]) == {"TW", "US"}
    assert analytics.portfolio_risk(flat, {"CASH": 0.5, "US": 0.5})[0] > 0


def test_period_and_ytd_change():
    s = pd.Series(
        [100.0, 110.0, 121.0], index=pd.to_datetime(["2025-12-31", "2026-01-02", "2026-01-05"]).date
    )
    assert analytics.period_change(s, 1) == pytest.approx(0.1)
    assert analytics.ytd_change(s) == pytest.approx(0.21)


def test_rate_changes_are_differences():
    """殖利率曾經是 0%：用差額，不能相除"""
    s = pd.Series([0.0, 0.0, 0.03], index=[date(2020, 12, 31), date(2021, 1, 4), date(2021, 1, 5)])
    assert analytics.period_change(s, 1, diff=True) == 0.03
    assert analytics.ytd_change(s, diff=True) == 0.03
