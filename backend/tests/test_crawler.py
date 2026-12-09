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
    status_code = 200
    headers: dict = {}

    def raise_for_status(self):
        pass


class Resp429(FakeResp):
    status_code = 429

    def __init__(self, retry_after=None):
        self.headers = {"Retry-After": retry_after} if retry_after else {}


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


def test_rate_limited_host_backs_off(monkeypatch):
    calls = []
    replies = [Resp429("120"), FakeResp()]

    def get(url, **kw):
        calls.append(url)
        return replies.pop(0)

    monkeypatch.setattr(feeds.httpx, "get", get)
    with pytest.raises(feeds.RateLimited):
        feeds.fetch_feed("https://news.google.com/rss/search?q=a")
    assert 60 < feeds.cooldown_remaining("news.google.com") <= 120  # 依 Retry-After
    # 暫停期間不送出請求（其他主機不受影響）
    with pytest.raises(feeds.RateLimited, match="暫停中"):
        feeds.fetch_feed("https://news.google.com/rss/search?q=b")
    assert len(calls) == 1
    assert feeds.fetch_feed("https://feeds.finance.yahoo.com/rss")  # 不同主機照常
    assert feeds.cooldown_remaining("feeds.finance.yahoo.com") == 0


def test_backoff_doubles_without_retry_after():
    assert feeds._limited("h.example", None) == feeds.BACKOFF_START
    assert feeds._limited("h.example", None) == feeds.BACKOFF_START * 2
    assert feeds._limited("h.example", "999999") == feeds.BACKOFF_MAX  # 上限 2 小時
    feeds._ok("h.example")
    assert feeds.cooldown_remaining("h.example") == 0


def test_queries_stop_after_rate_limit(anon, monkeypatch):
    calls = []

    def get(url, **kw):
        calls.append(url)
        return Resp429()

    monkeypatch.setattr(feeds.httpx, "get", get)
    with SessionLocal() as db:
        run = jobs.crawl_industry_news(db)
    assert run.status == "failed" and "429" in run.error
    assert len(calls) == 1  # 第一個查詢被限流後，其餘 6 個主題不再送出


def test_symbol_news_rotation(anon):
    from datetime import timedelta

    from app.models import Asset, CrawlRun

    now = datetime.now(UTC)
    with SessionLocal() as db:
        assets = [Asset(symbol=f"S{i}", name=f"S{i}") for i in range(15)]
        db.add_all(assets)
        # S0 一小時前剛更新、S1 十小時前、S2 兩天前，其餘從未更新
        for sym, hours in (("S0", 1), ("S1", 10), ("S2", 48)):
            db.add(
                CrawlRun(
                    job=f"symbol_news:{sym}",
                    status="success",
                    started_at=now - timedelta(hours=hours),
                )
            )
        db.commit()
        due = [a.symbol for a in jobs.symbol_news_due(db, assets, now)]
    # 從未更新的 12 檔優先（取前 10 檔）；S0 一小時前才更新，不在名單內
    assert due == [f"S{i}" for i in range(3, 13)]
    with SessionLocal() as db:
        # 只剩 S0～S2 時：S2（兩天前）先於 S1（十小時前），S0 不需要更新
        assert [a.symbol for a in jobs.symbol_news_due(db, assets[:3], now)] == ["S2", "S1"]


def test_japanese_news_queries(anon, monkeypatch):
    """日股新聞與東證個股用 Google News 日本版（hl=ja），其他維持台灣繁中"""
    calls = []

    def get(url, **kw):
        calls.append(url)
        return FakeResp()

    monkeypatch.setattr(feeds.httpx, "get", get)
    assert feeds.google_news_url("x", "ja").endswith("&hl=ja&gl=JP&ceid=JP:ja")
    assert "ceid=TW:zh-Hant" in feeds.google_news_url("x")
    with SessionLocal() as db:
        assert jobs.crawl_market_news(db).status == "success"
        assert jobs.crawl_symbol_news(db, "7203.T", "Toyota Motor").status == "success"
        assert jobs.crawl_symbol_news(db, "2330.TW", "台積電").status == "success"
    google = [u for u in calls if "news.google.com" in u]
    assert sum("ceid=JP:ja" in u for u in google) == 2  # 日股 + 7203.T
    assert any("7203" in u and "ceid=JP:ja" in u for u in google)
    assert any("ceid=TW:zh-Hant" in u and "%E5%8F%B0%E7%A9%8D%E9%9B%BB" in u for u in google)
