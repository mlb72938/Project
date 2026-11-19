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
    assert len(prices) == 63

    a = client.get("/api/analysis/AAPL?period=1y").json()
    assert a["data_source"] == "demo"
    assert len(a["series"]) == 252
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

    assert client.delete("/api/assets/AAPL").status_code == 204
    assert client.get("/api/assets").json() == []


def test_compare(client):
    for s in ("SPY", "QQQ"):
        client.post("/api/assets", json={"symbol": s, "asset_type": "etf"})
    r = client.post("/api/analysis/compare", json={"symbols": ["SPY", "QQQ"], "period": "6mo"})
    assert r.status_code == 200
    data = r.json()
    assert data["correlation"]["SPY"]["SPY"] == 1.0
    assert data["normalized"][0]["SPY"] == 100


def test_portfolio(client):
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
