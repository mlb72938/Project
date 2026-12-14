import pytest


def test_health(anon):
    r = anon.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_watchlist_and_analysis(client):
    r = client.post("/api/assets", json={"symbol": "aapl", "asset_type": "stock"})
    assert r.status_code == 201
    body = r.json()
    assert body["symbol"] == "AAPL"
    assert body["last_close"] > 0

    assert client.post("/api/assets", json={"symbol": "AAPL"}).status_code == 409
    assert len(client.get("/api/assets").json()) == 1

    prices = client.get("/api/assets/AAPL/prices?period=3mo").json()
    assert len(prices) == 64  # 63 筆日報酬

    a = client.get("/api/analysis/AAPL?period=1y").json()
    assert a["data_source"] == "demo"
    assert len(a["series"]) == 253  # 252 筆日報酬
    last = a["series"][-1]
    for key in (
        "sma60",
        "ema12",
        "k",
        "d",
        "willr14",
        "atr14",
        "adx14",
        "cci20",
        "obv",
        "mfi14",
        "roc12",
        "bias20",
        "macd_hist",
    ):
        assert last[key] is not None, key
    # 指標以完整歷史計算，因此區間第一天也已有 SMA60
    assert a["series"][0]["sma60"] is not None
    assert {"sortino_ratio", "calmar_ratio"} <= a["metrics"].keys()
    # 概覽與風險分頁的「1 年」是同一段區間，數字要一致
    year = next(
        h for h in client.get("/api/analysis/AAPL/risk").json()["horizons"] if h["horizon"] == "1Y"
    )
    for key, other in (
        ("sharpe_ratio", "sharpe"),
        ("sortino_ratio", "sortino"),
        ("annualized_volatility", "volatility"),
        ("period_return", "total_return"),
    ):
        assert a["metrics"][key] == pytest.approx(year[other]), key

    assert client.delete("/api/assets/AAPL").status_code == 204
    assert client.get("/api/assets").json() == []


def test_compare(client):
    for s in ("SPY", "QQQ"):
        client.post("/api/assets", json={"symbol": s, "asset_type": "etf"})
    r = client.post("/api/analysis/compare", json={"symbols": ["SPY", "QQQ"], "period": "6mo"})
    assert r.status_code == 200
    data = r.json()
    assert data["correlation"]["SPY"]["SPY"] == 1.0
    assert data["correlation_days"] == 1  # 都是美股：用日報酬
    assert data["normalized"][0]["SPY"] == 100


def test_portfolio(client):
    assert (
        client.patch("/api/auth/me", json={"base_currency": "USD"}).json()["base_currency"] == "USD"
    )
    r = client.post(
        "/api/portfolio/holdings", json={"symbol": "TSLA", "quantity": 10, "avg_cost": 100}
    )
    assert r.status_code == 201
    hid = r.json()["id"]
    client.post("/api/portfolio/holdings", json={"symbol": "MSFT", "quantity": 5, "avg_cost": 200})
    s = client.get("/api/portfolio").json()
    assert s["total_cost"] == 2000
    assert abs(sum(h["weight"] for h in s["holdings"]) - 1) < 1e-9
    assert s["annualized_volatility"] > 0

    r = client.patch(f"/api/portfolio/holdings/{hid}", json={"quantity": 20})
    assert r.json()["quantity"] == 20
    assert client.delete(f"/api/portfolio/holdings/{hid}").status_code == 204
    assert len(client.get("/api/portfolio").json()["holdings"]) == 1


def test_portfolio_converts_currencies(client):
    """台幣與美元持倉換算成基準幣別後才加總（以前直接把兩種幣別的數字相加）"""
    assert client.get("/api/auth/me").json()["base_currency"] == "TWD"  # 預設台幣
    client.post(
        "/api/portfolio/holdings", json={"symbol": "2330.TW", "quantity": 1000, "avg_cost": 500}
    )
    client.post("/api/portfolio/holdings", json={"symbol": "AAPL", "quantity": 10, "avg_cost": 100})
    s = client.get("/api/portfolio").json()
    usd = s["fx_rates"]["USD"]
    assert s["base_currency"] == "TWD" and 25 < usd < 40 and s["missing_fx"] == []
    tw, us = sorted(s["holdings"], key=lambda h: h["currency"])
    assert (tw["currency"], us["currency"]) == ("TWD", "USD")
    assert tw["fx_rate"] == 1 and us["fx_rate"] == usd
    assert us["cost_basis"] == 1000 and us["cost_basis_base"] == 1000 * usd
    assert s["total_cost"] == 500_000 + 1000 * usd
    assert s["total_value"] == tw["market_value_base"] + us["market_value_base"]
    assert abs(tw["weight"] + us["weight"] - 1) < 1e-9
    assert us["weight"] == us["market_value_base"] / s["total_value"]

    # 改成美元為基準：台幣持倉除以匯率
    client.patch("/api/auth/me", json={"base_currency": "USD"})
    s2 = client.get("/api/portfolio").json()
    # TWDUSD=X 是另一個報價序列，與 1 / USDTWD 只會接近、不會完全相等
    assert s2["base_currency"] == "USD" and s2["total_cost"] == pytest.approx(
        s["total_cost"] / usd, rel=0.05
    )
    assert client.patch("/api/auth/me", json={"base_currency": "XYZ"}).status_code == 422

    lt = client.get("/api/portfolio/lookthrough").json()
    assert lt["base_currency"] == "USD" and abs(lt["total_value"] - s2["total_value"]) < 1e-6
    o = client.post("/api/portfolio/optimize", json={"period": "1y"}).json()
    assert o["base_currency"] == "USD" and abs(o["total_value"] - s2["total_value"]) < 1e-6


def test_fx_minor_units_and_alignment():
    import pandas as pd

    from app.services import fx

    assert fx.normalize("GBp") == ("GBP", 0.01) and fx.normalize("twd") == ("TWD", 1.0)

    class Fake(fx.Converter):
        def _load(self, cur):
            return pd.Series([30.0, 31.0], index=pd.to_datetime(["2026-01-01", "2026-01-03"]).date)

    c = Fake(None, "TWD")
    close = pd.Series(
        [10.0, 10.0, 10.0], index=pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"]).date
    )
    # 1/2 沒有匯率（假日）：沿用前一天
    assert c.convert_close(close, "USD").tolist() == [300.0, 300.0, 310.0]
    assert c.rate("GBp") == 0.31 and c.rate("TWD") == 1.0
