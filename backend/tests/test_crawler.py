from datetime import UTC, datetime

import pytest

from app.crawler import feeds, jobs, sentiment
from app.database import SessionLocal

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Feed</title>
<item><title>Chip stocks surge to record high - Reuters</title><link>https://ex.com/a</link>
<source url="https://reuters.com">Reuters</source>
<pubDate>Tue, 17 Nov 2026 08:00:00 GMT</pubDate></item>
<item><title>Bank shares plunge on recession fear</title><link>https://ex.com/b</link></item>
</channel></rss>"""


class FakeResp:
    content = RSS

    def raise_for_status(self):
        pass


@pytest.fixture()
def fake_rss(monkeypatch):
    monkeypatch.setattr(feeds.httpx, "get", lambda *a, **k: FakeResp())


def test_sentiment():
    assert sentiment.score("台積電大漲創新高") > 0
    assert sentiment.score("股市重挫 市場恐慌") < 0
    assert sentiment.score("今天天氣很好") == 0


def test_fetch_feed_parses_and_strips_source(fake_rss):
    items = feeds.fetch_feed("https://example.com/rss")
    assert items[0]["title"] == "Chip stocks surge to record high"
    assert items[0]["source"] == "Reuters"
    assert items[0]["published_at"] == datetime(2026, 11, 17, 8, tzinfo=UTC)
    assert items[1]["source"] == "Feed"


def test_jobs_dedupe_and_api(client, fake_rss):
    with SessionLocal() as db:
        run = jobs.crawl_market_news(db)
        assert run.status == "success" and run.items == 2  # 4 個查詢回傳相同 URL → 去重
        assert jobs.crawl_market_news(db).items == 0
        assert jobs.refresh_market_overview(db).status == "success"

    news = client.get("/api/market/news?category=market").json()
    assert len(news) == 2
    assert news[0]["sentiment"] > 0 and news[1]["sentiment"] < 0
    assert client.get("/api/market/news?q=bank").json()[0]["url"] == "https://ex.com/b"

    ov = client.get("/api/market/overview").json()
    assert len(ov["indicators"]) > 20
    assert ov["yield_spread_10y_3m"] is not None
    assert any("VIX" in h for h in ov["highlights"])

    runs = client.get("/api/market/crawl-runs").json()
    assert {r["job"] for r in runs} >= {"market_news", "market_overview"}


def test_failed_crawl_is_recorded(client, monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("offline")

    monkeypatch.setattr(feeds.httpx, "get", boom)
    with SessionLocal() as db:
        run = jobs.crawl_industry_news(db)
    assert run.status == "failed" and "offline" in run.error


def test_expectations(client):
    r = client.get("/api/market/expectations/AAPL")
    assert r.status_code == 200
    data = r.json()
    assert data["data_source"] == "demo"
    assert data["data"]["targetMeanPrice"] > 0
