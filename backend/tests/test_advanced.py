import numpy as np
import pandas as pd
import pytest

from app.services import analytics, optimizer, rating, risk
from app.services.analytics import indicators
from app.services.market_data import period_bars


def _close(n=800, mu=0.0004, sigma=0.01, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2022-01-03", periods=n).date
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(mu, sigma, n))), index=idx)


# ---------------------------------------------------------------- 風險
def test_horizon_table_respects_available_data():
    rows = risk.horizon_table(_close(300), None, 0.0)
    assert [r["horizon"] for r in rows] == ["1M", "3M", "6M", "1Y"]  # 300 天不足 3Y
    one = rows[-1]
    assert one["cvar_95"] <= one["var_95"] < 0
    assert 0 <= one["win_rate"] <= 1
    assert one["rr"].startswith("RR")


def test_beta_and_grade():
    c = _close()
    rows = risk.horizon_table(c, c * 2, 0.0)
    assert rows[0]["beta"] == pytest.approx(1.0) and rows[0]["correlation"] == pytest.approx(1.0)
    assert risk.risk_grade(0.03)[0] == "RR1" and risk.risk_grade(0.5)[0] == "RR5"
    assert risk.default_benchmark("2330.TW") == "^TWII"
    assert risk.default_benchmark("AAPL") == "^GSPC"


def test_rolling_series():
    pts = risk.rolling_series(_close(), _close(seed=1), window=63)
    assert pts[-1]["vol"] > 0 and pts[-1]["drawdown"] <= 0 and "beta" in pts[-1]


def test_rolling_series_covers_the_longest_period():
    """頁面可以選 5 年，滾動圖的資料也要有 5 年（和其他分頁同樣是 1260 筆報酬）"""
    close = _close(1400)
    pts = risk.rolling_series(close, None)
    assert len(pts) == period_bars("5y") == 1261
    assert pts[0]["date"] == close.index[-1261] and pts[-1]["date"] == close.index[-1]


def test_beta_survives_days_when_only_one_side_trades():
    """商品固定是基準的 2 倍：任何一邊休市，Beta 都要是 2，而且不能留下一整段空白"""
    bench = _close(300)
    rets = 2 * bench.pct_change().fillna(0)
    asset = 100 * (1 + rets).cumprod()
    asset_only, bench_only = bench.index[150], bench.index[200]
    b, a = bench.drop(asset_only), asset.drop(bench_only)

    pts = {p["date"]: p["beta"] for p in risk.rolling_series(a, b, window=63)}
    assert pts[asset_only] is None  # 基準休市那天沒有 Beta
    after = [v for d, v in pts.items() if d > bench.index[64] and d != asset_only]
    assert None not in after
    assert after == pytest.approx([2.0] * len(after), abs=0.02)

    year = risk.horizon_table(a, b, 0.0)[-1]
    assert year["horizon"] == "1Y" and year["beta"] == pytest.approx(2.0, abs=0.01)
    assert year["correlation"] == pytest.approx(1.0, abs=0.001)
    assert analytics.compute_metrics(a, benchmark=b)["beta"] == pytest.approx(2.0, abs=0.01)


def test_rolling_beta_stops_where_the_benchmark_stops():
    """基準沒有更新時，最後一段維持空白，不沿用舊的 Beta"""
    close = _close(200)
    pts = risk.rolling_series(close, _close(200, seed=1).iloc[:-5], window=63)
    assert [p["beta"] for p in pts[-5:]] == [None] * 5
    assert pts[-6]["beta"] is not None


def test_sharpe_is_the_same_on_every_page():
    """個股、風險、滾動圖、評分、投資組合、資產配置對同一段價格要算出同一個夏普值"""
    rf = 0.015
    close = _close(253, mu=0.001, sigma=0.03)  # 高波動時，算術與幾何平均差很多
    expected = analytics.compute_metrics(close, rf)["sharpe_ratio"]
    year = risk.horizon_table(close, None, rf)[-1]
    assert year["horizon"] == "1Y"
    assert year["sharpe"] == pytest.approx(expected)
    assert year["sortino"] == pytest.approx(analytics.compute_metrics(close, rf)["sortino_ratio"])
    rolling = risk.rolling_series(close, None, window=252, risk_free=rf)
    assert rolling[-1]["sharpe"] == pytest.approx(expected)
    assert any(f"{expected:.2f}" in d for d in rating.risk_factor(close, rf).details)
    assert analytics.portfolio_risk({"A": close}, {"A": 1.0}, rf)[1] == pytest.approx(expected)
    res = optimizer.optimize({"A": close, "B": _close(253, seed=5)}, None, rf)
    assert res["assets"][0]["sharpe"] == pytest.approx(expected)


# ---------------------------------------------------------------- 評價
def _ohlcv(close: pd.Series) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1000.0,
        },
        index=close.index,
    )


def test_rating_uptrend_beats_downtrend():
    up = indicators(_ohlcv(_close(mu=0.002, sigma=0.008)))
    down = indicators(_ohlcv(_close(mu=-0.002, sigma=0.008)))
    r_up = rating.build_rating(up, 0.0, None, [])
    r_down = rating.build_rating(down, 0.0, None, [])
    assert r_up["score"] > 60 > 40 > r_down["score"]
    expected_missing = {"估值", "基本面品質", "新聞情緒", "相對強弱", "產業趨勢", "籌碼"}
    assert set(r_up["missing"]) == expected_missing  # 缺資料的面向被排除
    assert sum(f["weight"] for f in r_up["factors"]) == pytest.approx(1.0, abs=1e-2)
    assert [h["key"] for h in r_up["horizons"]] == ["short", "mid", "long"]
    plan = r_up["plan"]
    assert plan["stop_loss"] < plan["close"] and 0 < plan["max_position_pct"] <= 1


def test_rating_valuation_and_sentiment():
    ind = indicators(_ohlcv(_close()))
    last = float(ind["close"].iloc[-1])
    cheap = {
        "targetMeanPrice": last * 1.4,
        "recommendationMean": 1.6,
        "trailingPE": 30,
        "forwardPE": 20,
    }
    pricey = {
        "targetMeanPrice": last * 0.8,
        "recommendationMean": 3.8,
        "trailingPE": 20,
        "forwardPE": 45,
    }
    f_cheap = rating.valuation_factor(cheap, last)
    f_pricey = rating.valuation_factor(pricey, last)
    assert f_cheap.score > 70 > 30 > f_pricey.score
    assert (
        rating.sentiment_factor([0.5, 0.6, 0.4]).score
        > rating.sentiment_factor([-0.5, -0.6, -0.4]).score
    )
    assert rating.sentiment_factor([0.5]).score is None


# ---------------------------------------------------------------- 最佳化
def _universe():
    return {
        "LOWVOL": _close(mu=0.0002, sigma=0.004, seed=1),
        "MID": _close(mu=0.0005, sigma=0.010, seed=2),
        "HIGH": _close(mu=0.0009, sigma=0.020, seed=3),
    }


def test_optimizer_properties():
    res = optimizer.optimize(_universe(), {"HIGH": 0.8, "MID": 0.2}, rf=0.0, max_weight=1.0)
    ports = {p["key"]: p for p in res["portfolios"]}
    for p in ports.values():
        assert sum(p["weights"].values()) == pytest.approx(1.0, abs=1e-3)
        assert all(w >= -1e-9 for w in p["weights"].values())
    # 最小變異的波動最低；最大夏普的夏普最高
    assert ports["min_variance"]["vol"] <= min(p["vol"] for p in ports.values()) + 1e-6
    assert ports["max_sharpe"]["sharpe"] >= max(p["sharpe"] for p in ports.values()) - 1e-4
    # 風險平價：各資產風險貢獻接近相等
    rc = list(ports["risk_parity"]["risk_contrib"].values())
    assert max(rc) - min(rc) < 0.02
    # 前緣單調：報酬增加時波動不減
    vols = [p["vol"] for p in res["frontier"]]
    assert all(b >= a - 1e-6 for a, b in zip(vols, vols[1:], strict=False))
    assert "current" in ports and len(res["cloud"]) == 1500


def test_optimizer_max_weight_and_advice():
    res = optimizer.optimize(_universe(), {"HIGH": 1.0}, rf=0.0, max_weight=0.5)
    for p in res["portfolios"]:
        if p["key"] != "current":
            assert max(p["weights"].values()) <= 0.5 + 1e-6
    tips = optimizer.portfolio_advice(res, 10000)
    assert any("集中度" in t for t in tips)


def test_optimizer_keeps_daily_volatility_per_asset():
    """跨市場的相關性用 5 日報酬，但單一資產的波動要和個股頁（日報酬）一致"""
    closes = {f"{s}.T": c for s, c in _universe().items()}
    res = optimizer.optimize(closes, None, rf=0.0)
    assert res["correlation_days"] == 5
    for a in res["assets"]:
        daily = closes[a["symbol"]].pct_change().std() * np.sqrt(252)
        assert a["vol"] == pytest.approx(daily)


def test_optimizer_names_assets_without_price_changes():
    """價格完全不變的商品波動為 0，以前會回傳英文的 Singular matrix"""
    closes = {"A": _close(253, seed=5), "B": _close(253, seed=6)}
    flat = closes["A"] * 0 + 50
    with pytest.raises(optimizer.OptimizationError, match="FLAT, HALTED 在這段期間的價格沒有變動"):
        optimizer.optimize({**closes, "FLAT": flat, "HALTED": flat * 2}, None, rf=0.0)
    assert optimizer.optimize(closes, None, rf=0.0)["symbols"] == ["A", "B"]


def test_optimizer_errors():
    with pytest.raises(optimizer.OptimizationError):
        optimizer.optimize({"A": _close()}, None, 0.0)
    with pytest.raises(optimizer.OptimizationError):
        optimizer.optimize({"A": _close(30), "B": _close(30, seed=2)}, None, 0.0)


# ---------------------------------------------------------------- API
def test_api_risk_rating_optimize(client):
    client.post("/api/assets", json={"symbol": "AAPL"})
    r = client.get("/api/analysis/AAPL/risk").json()
    assert r["benchmark"] == "^GSPC"
    assert [h["horizon"] for h in r["horizons"]] == ["1M", "3M", "6M", "1Y", "3Y", "5Y"]
    assert r["rr"] and r["rolling"][-1]["beta"] is not None
    # 指定基準時，表格與滾動圖都改用它
    client.post("/api/assets", json={"symbol": "SPY"})
    spy = client.get("/api/analysis/AAPL/risk", params={"benchmark": "SPY"}).json()
    assert spy["benchmark"] == "SPY"
    assert spy["horizons"][3]["beta"] != r["horizons"][3]["beta"]
    assert spy["rolling"][-1]["beta"] != r["rolling"][-1]["beta"]

    rt = client.get("/api/analysis/AAPL/rating").json()
    assert 0 <= rt["score"] <= 100 and rt["rating"]
    assert {f["key"] for f in rt["factors"]} == {
        "trend",
        "momentum",
        "relative",
        "risk",
        "valuation",
        "fundamental",
        "sentiment",
        "industry",
        "chips",
    }
    assert rt["sector"]["source"] == "yfinance" and rt["sector"]["profile"]
    assert rt["calibration"] is None  # 尚未回測：畫面標示僅供參考
    assert rt["benchmark"] == "^GSPC" and rt["confidence"]["level"] in {"高", "中", "低"}
    assert [x["horizon"] for x in rt["scenarios"]] == ["1 個月", "3 個月", "1 年"]
    assert rt["scenarios"][0]["bear"] < rt["scenarios"][0]["base"] < rt["scenarios"][0]["bull"]
    assert rt["suitability"]["profile"] == "穩健型" and len(rt["checklist"]["entry"]) == 6
    assert len(rt["history"]) >= 40

    assert client.post("/api/portfolio/optimize", json={}).status_code == 422  # 無持倉
    for sym, q in (("AAPL", 10), ("MSFT", 5), ("TLT", 20)):
        client.post("/api/portfolio/holdings", json={"symbol": sym, "quantity": q, "avg_cost": 100})
    o = client.post("/api/portfolio/optimize", json={"period": "3y", "max_weight": 0.6})
    assert o.status_code == 200, o.text
    body = o.json()
    assert set(body["symbols"]) == {"AAPL", "MSFT", "TLT"}
    assert body["portfolios"][0]["key"] == "current" and body["advice"]
    assert body["total_value"] > 0 and len(body["backtest"]) > 100
    assert body["correlation_days"] == 1  # 都是美股：用日報酬
    # 也可以指定任意商品（不必持有）
    o2 = client.post("/api/portfolio/optimize", json={"symbols": ["SPY", "GLD"], "period": "1y"})
    assert o2.status_code == 200 and "current" not in {p["key"] for p in o2.json()["portfolios"]}


def test_score_history_cache():
    """評分走勢以代號＋最後一根 K 棒快取：同一份資料只算一次，資料更新後重算"""
    from app.services import rating as r

    ind = indicators(_ohlcv(_close(mu=0.001, sigma=0.01)))
    r._HISTORY_CACHE.clear()
    key = ("X", str(ind.index[-1]), len(ind), None, None)
    first = r.cached_score_history(key, ind, None, 0.0)
    assert r.cached_score_history(key, ind.iloc[:10], None, 0.0) is first  # 命中快取
    newer = ("X", str(ind.index[-2]), len(ind) - 1, None, None)
    assert r.cached_score_history(newer, ind.iloc[:-1], None, 0.0) is not first
    assert len(r._HISTORY_CACHE) == 2
