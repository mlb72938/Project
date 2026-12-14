import httpx

from app import alerts
from app.config import get_settings


def test_version_and_metrics(client):
    v = client.get("/api/version").json()
    assert v["version"] == "dev" and "uptime_seconds" in v
    client.get("/api/assets")
    m = client.get("/metrics")
    assert m.status_code == 200
    body = m.text
    assert 'finapp_http_requests_total{method="GET",route="/api/assets",status="200"}' in body
    assert "finapp_db_up 1.0" in body and "finapp_build_info" in body
    # 爬蟲指標的 label 不能叫 job：Prometheus 會改名成 exported_job，告警與圖例會顯示 backend
    assert 'finapp_crawl_failures_24h{crawl_job="market_news"}' in body
    assert "{job=" not in body


def test_alert_webhook_requires_token_and_stores(client, monkeypatch):
    payload = {
        "status": "firing",
        "alerts": [
            {
                "status": "firing",
                "fingerprint": "abc123",
                "labels": {"alertname": "BackendDown", "severity": "critical"},
                "annotations": {"summary": "後端無回應", "description": "up == 0 超過 1 分鐘"},
                "startsAt": "2026-11-20T10:00:00Z",
                "endsAt": "0001-01-01T00:00:00Z",
            }
        ],
    }
    assert client.post("/api/ops/alerts", json=payload).status_code == 401  # 未設定 token
    monkeypatch.setattr(get_settings(), "alert_webhook_token", "s3cret")
    assert (
        client.post(
            "/api/ops/alerts", json=payload, headers={"Authorization": "Bearer wrong"}
        ).status_code
        == 401
    )
    r = client.post("/api/ops/alerts", json=payload, headers={"Authorization": "Bearer s3cret"})
    assert r.status_code == 202 and r.json()["received"] == 1

    st = client.get("/api/ops/status").json()
    assert [a["name"] for a in st["active_alerts"]] == ["BackendDown"]
    # 收到 resolved 後就不再列為觸發中
    payload["alerts"][0]["status"] = "resolved"
    client.post("/api/ops/alerts", json=payload, headers={"Authorization": "Bearer s3cret"})
    assert client.get("/api/ops/status").json()["active_alerts"] == []
    assert len(client.get("/api/ops/alerts").json()) == 2


def test_alert_without_resolved_notice_is_checked_with_alertmanager(client, monkeypatch):
    """「已恢復」的通知沒送到時，以 Alertmanager 為準；連不上時照資料庫顯示"""

    def alert(name: str, fingerprint: str) -> dict:
        return {
            "status": "firing",
            "fingerprint": fingerprint,
            "labels": {"alertname": name, "severity": "warning"},
            "annotations": {"summary": name},
        }

    def active() -> list[str]:
        return sorted(a["name"] for a in client.get("/api/ops/status").json()["active_alerts"])

    calls: list[str] = []
    reply: dict = {}

    def get(url, **kw):
        calls.append(url)
        if "error" in reply:
            raise reply["error"]
        return httpx.Response(
            reply.get("code", 200), json=reply["json"], request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(alerts.httpx, "get", get)
    s = get_settings()
    monkeypatch.setattr(s, "alert_webhook_token", "s3cret")
    monkeypatch.setattr(s, "alertmanager_url", "http://alertmanager:9093/")
    assert active() == [] and calls == []  # 沒有觸發中的紀錄就不必問

    client.post(
        "/api/ops/alerts",
        json={"alerts": [alert("CrawlerStale", "f1"), alert("HighLatency", "f2")]},
        headers={"Authorization": "Bearer s3cret"},
    )
    reply["json"] = [{"fingerprint": "f2"}]  # f1 已經恢復，但沒有收到通知
    assert active() == ["HighLatency"]
    assert calls == ["http://alertmanager:9093/api/v2/alerts"]
    reply["json"] = []
    assert active() == []

    both = ["CrawlerStale", "HighLatency"]
    reply["json"] = {"message": "not a list"}
    assert active() == both
    reply.update(code=503, json=[])
    assert active() == both
    reply["error"] = httpx.ConnectError("down")
    assert active() == both
    calls.clear()
    monkeypatch.setattr(s, "alertmanager_url", "")  # 沒有啟用監控
    assert active() == both and calls == []


def test_etf_profile_compare_and_holders(client):
    p = client.get("/api/etf/SPY").json()
    assert p["data_source"] == "demo" and len(p["holdings"]) == 10
    assert 0 < p["top10_weight"] <= 1 and p["sector_weights"]

    r = client.post(
        "/api/etf/compare", json={"symbols": ["SPY", "QQQ", "0050.TW"], "period": "6mo"}
    )
    assert r.status_code == 200, r.text
    c = r.json()
    ov = c["overlap"]
    assert ov["SPY"]["QQQ"] == ov["QQQ"]["SPY"] and 0 <= ov["SPY"]["QQQ"] <= 1
    assert ov["SPY"]["SPY"] == p["top10_weight"]
    assert c["holdings"][0]["count"] >= 1 and c["sectors"] and len(c["metrics"]) == 3

    some_stock = p["holdings"][0]["symbol"]
    holders = client.get(f"/api/etf/holders/{some_stock}").json()
    assert any(h["etf"] == "SPY" for h in holders)


def test_lookthrough(client):
    client.post("/api/portfolio/holdings", json={"symbol": "SPY", "quantity": 10, "avg_cost": 100})
    lt = client.get("/api/portfolio/lookthrough").json()
    assert lt["etf_value"] == lt["total_value"] > 0
    assert abs(sum(e["weight"] for e in lt["exposures"]) - 1) < 1e-6
    assert any(e["symbol"].startswith("其他") for e in lt["exposures"])


def test_risk_profile_update_affects_suitability(client):
    assert client.get("/api/auth/me").json()["risk_profile"] == "balanced"
    r = client.patch("/api/auth/me", json={"risk_profile": "conservative"})
    assert r.json()["risk_profile"] == "conservative"
    assert client.patch("/api/auth/me", json={"risk_profile": "yolo"}).status_code == 422
    client.post("/api/assets", json={"symbol": "TSLA"})
    s = client.get("/api/analysis/TSLA/rating").json()["suitability"]
    assert s["profile"] == "保守型" and s["max_weight"] <= 0.05


def test_stock_is_not_treated_as_etf(client, monkeypatch):
    """yfinance 對一般股票丟出 No Fund data found：必須判定為非 ETF，不可用模擬資料填補。"""
    import types

    import yfinance as yf

    class FakeFunds:
        @property
        def top_holdings(self):
            raise Exception("2330.TW: No Fund data found.")

    fake = types.SimpleNamespace(info={}, funds_data=FakeFunds())
    monkeypatch.setattr(yf, "Ticker", lambda s: fake)
    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    monkeypatch.setattr(get_settings(), "fallback_to_demo", True)
    assert client.get("/api/etf/2330.TW").status_code == 404

    fake.info = {"quoteType": "EQUITY"}
    assert client.get("/api/etf/AAPL").status_code == 404


def test_concurrent_etf_profile_creation_reuses_existing(anon, monkeypatch):
    """兩個請求同時抓同一檔 ETF：後寫入的那個改用已寫入的資料，而不是回 500（開發模式實測發現）"""
    from datetime import UTC, datetime

    from app.crawler import etf as etf_svc
    from app.database import SessionLocal
    from app.models import EtfProfile

    real_fetch = etf_svc.fetch_profile

    def fetch_while_other_request_inserts(symbol):
        data = real_fetch(symbol)
        with SessionLocal() as other:  # 模擬另一個請求在這段期間先寫入
            other.add(
                EtfProfile(
                    symbol=symbol,
                    name="other",
                    fetched_at=datetime.now(UTC),
                    **{k: data[k] for k in ("holdings", "sector_weights", "asset_classes")},
                )
            )
            other.commit()
        return data

    monkeypatch.setattr(etf_svc, "fetch_profile", fetch_while_other_request_inserts)
    with SessionLocal() as db:
        row = etf_svc.get_profile(db, "SPY")
        assert row.symbol == "SPY" and row.name == "other"


def test_request_metrics_use_route_templates(client):
    """標籤是路由樣板，不是實際路徑：每個代號一條時間序列會讓 Prometheus 的資料一直變多"""
    client.post("/api/assets", json={"symbol": "AAPL"})
    assert client.get("/api/assets/AAPL").status_code == 200
    assert client.get("/api/analysis/AAPL/rating").status_code == 200
    assert client.get("/api/no-such-page/AAPL").status_code == 404
    lines = [
        ln for ln in client.get("/metrics").text.splitlines() if ln.startswith("finapp_http_req")
    ]
    assert any('route="/api/assets/{symbol}"' in ln for ln in lines)
    assert any('route="/api/analysis/{symbol}/rating"' in ln for ln in lines)
    assert any('route="unmatched"' in ln for ln in lines)
    assert not [ln for ln in lines if "AAPL" in ln]
