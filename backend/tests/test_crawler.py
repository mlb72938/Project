from datetime import UTC, datetime

import pytest
from sqlalchemy import select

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


def test_watched_prices_refresh_stale_assets(client):
    """觀察清單與持倉中超過 12 小時沒更新的商品由爬蟲更新（清單頁只讀資料庫）"""
    from datetime import timedelta

    from app.models import Asset

    client.post("/api/assets", json={"symbol": "AAPL"})
    client.post("/api/assets", json={"symbol": "MSFT"})
    client.post("/api/portfolio/holdings", json={"symbol": "TLT", "quantity": 1, "avg_cost": 90})
    old = datetime.now(UTC) - timedelta(days=3)
    with SessionLocal() as db:
        for a in db.scalars(select(Asset)):
            a.updated_at = old
        db.query(Asset).filter(Asset.symbol == "MSFT").update({"updated_at": datetime.now(UTC)})
        db.commit()
        run = jobs.refresh_watched_prices(db)
        assert run.status == "success" and run.items == 2  # AAPL、TLT；MSFT 還新
        fresh = {
            a.symbol for a in db.scalars(select(Asset)) if a.updated_at.replace(tzinfo=UTC) > old
        }
    assert fresh == {"AAPL", "MSFT", "TLT"}


def test_interrupted_runs_are_closed(anon):
    from datetime import timedelta

    from app.models import CrawlRun

    with SessionLocal() as db:
        now = datetime.now(UTC)
        db.add(CrawlRun(job="market_news", status="running", started_at=now - timedelta(days=4)))
        db.add(CrawlRun(job="tw_chips", status="running", started_at=now))  # 還在執行
        db.commit()
        assert jobs.close_interrupted_runs(db) == 1
        runs = {r.job: r for r in db.scalars(select(CrawlRun))}
    assert runs["market_news"].status == "failed" and "中斷" in runs["market_news"].error
    assert runs["tw_chips"].status == "running"


def test_old_news_is_not_kept(anon):
    """發布超過保留天數的新聞不存、已存的也清除（以前只看抓取時間，RSS 偶爾回傳幾個月前的文章）"""
    from datetime import timedelta

    from app.models import NewsArticle

    now = datetime.now(UTC)
    items = [
        {
            "title": "新",
            "url": "https://ex.com/new",
            "source": "",
            "summary": "",
            "published_at": now,
        },
        {
            "title": "舊",
            "url": "https://ex.com/old",
            "source": "",
            "summary": "",
            "published_at": now - timedelta(days=200),
        },
    ]
    with SessionLocal() as db:
        assert jobs.save_articles(db, items, "symbol", "AAPL") == 1
        db.add(
            NewsArticle(
                title="以前存的舊文",
                url="https://ex.com/older",
                source="",
                summary="",
                category="symbol",
                tag="AAPL",
                sentiment=0,
                published_at=now - timedelta(days=90),
            )
        )
        db.commit()
        assert jobs.purge_old_news(db) == 1
        assert [n.title for n in db.scalars(select(NewsArticle))] == ["新"]


def test_tw_symbol_news_uses_chinese_name(anon, monkeypatch):
    """台股個股以證交所中文簡稱搜尋（yfinance 的英文法定名稱搜中文新聞會混入不相關結果）"""
    from app.models import TwSecurity

    calls = []
    monkeypatch.setattr(feeds.httpx, "get", lambda url, **kw: calls.append(url) or FakeResp())
    with SessionLocal() as db:
        db.add(
            TwSecurity(
                code="2330",
                market="TWSE",
                name="台積電",
                industry_code="24",
                updated_at=datetime.now(UTC),
            )
        )
        db.commit()
        jobs.crawl_symbol_news(db, "2330.TW", "TAIWAN SEMICONDUCTOR MANUFACTURING")
    google = [u for u in calls if "news.google.com" in u]
    assert google and "%E5%8F%B0%E7%A9%8D%E9%9B%BB" in google[0] and "TAIWAN" not in google[0]
