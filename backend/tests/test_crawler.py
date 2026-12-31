from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from app.crawler import feeds, jobs, sentiment
from app.database import SessionLocal

# 發布時間要在保留期間（news_retention_days）內，否則爬蟲不存；寫死日期會隨時間過期而失敗
PUBLISHED = (datetime.now(UTC) - timedelta(days=1)).replace(
    hour=8, minute=0, second=0, microsecond=0
)
RSS = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>Feed</title>
<item><title>Chip stocks surge to record high - Reuters</title><link>https://ex.com/a</link>
<source url="https://reuters.com">Reuters</source>
<pubDate>{format_datetime(PUBLISHED, usegmt=True)}</pubDate></item>
<item><title>Bank shares plunge on recession fear</title><link>https://ex.com/b</link></item>
</channel></rss>""".encode()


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
    assert items[0]["published_at"] == PUBLISHED
    assert items[1]["source"] == "Feed"


def test_jobs_dedupe_and_api(client, fake_rss):
    with SessionLocal() as db:
        run = jobs.crawl_market_news(db)
        assert run.status == "success" and run.items == 2  # 4 個查詢回傳相同 URL → 去重
        assert jobs.crawl_market_news(db).items == 0
        assert jobs.refresh_market_overview(db).status == "success"
        assert jobs.refresh_treasury_yields(db).status == "success"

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


def test_old_crawl_runs_are_purged(anon):
    """超過保留天數的執行紀錄清除，但每個工作最後一筆與最後一次成功的紀錄保留，
    排程與「多久沒成功」的判斷不變"""
    from datetime import timedelta

    from app.models import CrawlRun

    now = datetime.now(UTC)
    rows = [
        ("tw_chips", "success", 40),  # 刪：之後還有成功
        ("tw_chips", "failed", 35),  # 刪
        ("tw_chips", "success", 10),  # 保留期限內
        ("rating_calibration", "success", 50),  # 最後一次成功：保留
        ("rating_calibration", "failed", 45),  # 刪
        ("rating_calibration", "failed", 31),  # 最後一筆：保留
        ("symbol_news:AAPL", "success", 60),  # 唯一一筆：保留
        ("market_news", "failed", 1),
    ]
    with SessionLocal() as db:
        for job, status, days in rows:
            t = now - timedelta(days=days)
            db.add(CrawlRun(job=job, status=status, started_at=t, finished_at=t))
            db.commit()
        assert not jobs.due(db, "tw_chips", 24 * 14)
        assert jobs.purge_old_runs(db) == 3
        left = {
            (r.job, r.status, round((now - jobs._utc(r.started_at)).days))
            for r in db.scalars(select(CrawlRun))
        }
        assert left == {
            ("tw_chips", "success", 10),
            ("rating_calibration", "success", 50),
            ("rating_calibration", "failed", 31),
            ("symbol_news:AAPL", "success", 60),
            ("market_news", "failed", 1),
        }
        assert not jobs.due(db, "tw_chips", 24 * 14)  # 最後一次成功還在，不會被當成從沒跑過
        assert jobs.purge_old_runs(db) == 0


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


def _rss(*entries: tuple[str, str, str, datetime]) -> FakeResp:
    """(標題, 網址, 來源, 發布時間) → Google News 格式的 RSS 回應"""
    body = "".join(
        f"<item><title>{title} - {source}</title><link>{url}</link>"
        f'<source url="https://s.example">{source}</source>'
        f"<pubDate>{format_datetime(at)}</pubDate></item>"
        for title, url, source, at in entries
    )
    resp = FakeResp()
    resp.content = f'<rss version="2.0"><channel><title>G</title>{body}</channel></rss>'.encode()
    return resp


def _topic(url: str) -> str:
    """請求網址 → 產業主題"""
    q = parse_qs(urlsplit(url).query)["q"][0]
    return next(tag for tag, query in jobs.INDUSTRY_TOPICS if query == q)


def test_partial_crawl_retries_only_the_missed_topics(client, monkeypatch):
    """抓到一半被限流：記成「部分完成」而不是成功，下一輪只補漏掉的主題"""
    calls: list[str] = []
    limited_at: set[str] = {"金融"}
    now = datetime.now(UTC)

    def get(url, **kw):
        topic = _topic(url)
        calls.append(topic)
        if topic in limited_at:
            return Resp429()
        return _rss((f"{topic}產業的一則新聞", f"https://ex.com/{topic}", "甲報", now))

    monkeypatch.setattr(feeds.httpx, "get", get)
    topics = [tag for tag, _ in jobs.INDUSTRY_TOPICS]
    with SessionLocal() as db:
        run = jobs.crawl_industry_news(db)
        assert calls == topics[:4]
        assert run.status == "partial" and run.items == 3  # 已抓到的照常保留
        assert "429" in run.error
        assert jobs.missed_tags(run) == set(topics[3:])
        assert jobs.due(db, "industry_news", jobs.INDUSTRY_NEWS_HOURS)  # 不必再等 2 小時

        jobs_status = client.get("/api/ops/status", headers={"Accept-Language": "en"}).json()
        job = next(j for j in jobs_status["crawl_jobs"] if j["job"] == "industry_news")
        assert job["last_status"] == "partial"
        assert "not requested (source paused)" in job["error"] and "未送出" not in job["error"]

        # 暫停結束後的下一輪：只送漏掉的四個主題，全部完成才算成功
        feeds._cooldown.clear()
        limited_at.clear()
        calls.clear()
        run = jobs.crawl_industry_news(db)
        assert calls == topics[3:] and run.status == "success" and run.error == ""
        assert not jobs.due(db, "industry_news", jobs.INDUSTRY_NEWS_HOURS)

        calls.clear()
        jobs.crawl_industry_news(db)
        assert calls == topics  # 上一輪完整：全部照原本的順序


def test_missed_topics_go_first_after_a_long_gap(anon, monkeypatch):
    """部分完成之後隔了很久（例如主機暫停）：全部重抓，漏掉的排前面"""
    from app.models import CrawlRun

    calls: list[str] = []

    def get(url, **kw):
        calls.append(_topic(url))
        return _rss()

    monkeypatch.setattr(feeds.httpx, "get", get)
    with SessionLocal() as db:
        db.add(
            CrawlRun(
                job="industry_news",
                status="partial",
                error="能源：news.google.com 回應 429 請求太頻繁；航運：未送出（來源暫停中）",
                started_at=datetime.now(UTC) - timedelta(hours=10),
            )
        )
        db.commit()
        assert jobs.crawl_industry_news(db).status == "success"
    assert calls[:2] == ["能源", "航運"] and len(calls) == len(jobs.INDUSTRY_TOPICS)


def test_one_failing_query_does_not_hide_the_others(anon, monkeypatch):
    """其他查詢成功但沒有新文章時，以前會整輪記成失敗"""

    def get(url, **kw):
        if "Fed" in url:
            raise ConnectionError("offline")
        return _rss()

    monkeypatch.setattr(feeds.httpx, "get", get)
    with SessionLocal() as db:
        run = jobs.crawl_market_news(db)
        assert run.status == "partial" and run.items == 0
        assert jobs.missed_tags(run) == {"總經"}


def test_industry_news_reads_the_whole_feed_and_drops_repeats(anon, monkeypatch):
    from app.models import NewsArticle

    now = datetime.now(UTC)
    old = now - timedelta(days=5)
    entries = [(f"金控獲利報導第 {i} 篇", f"https://ex.com/{i}", "甲報", old) for i in range(45)]
    entries += [
        ("金控今天的新消息", "https://ex.com/new", "甲報", now),  # 依相關性排在 30 名之後
        ("金控今天的新消息", "https://ex.com/new-2", "甲報", now),  # 同一篇的另一個網址
        ("金控 今天的新消息", "https://ex.com/new-3", "乙報", now),  # 轉載，多一個空白
        ("iKnow", "https://ex.com/iknow", "科技產業資訊室", now),
        ("太平洋新聞網", "https://ex.com/site", "太平洋新聞網", now),
    ]
    monkeypatch.setattr(
        feeds.httpx,
        "get",
        lambda url, **kw: _rss(*entries) if _topic(url) == "金融" else _rss(),
    )
    with SessionLocal() as db:
        db.add(
            NewsArticle(
                title="金控獲利報導第 0 篇",
                url="https://ex.com/last-month",
                source="甲報",
                summary="",
                category="industry",
                tag="金融",
                sentiment=0,
                published_at=now - timedelta(days=20),  # 超過 7 天：不是轉載，新的照存
            )
        )
        db.commit()
        assert jobs.crawl_industry_news(db).items == 46
        titles = [
            n.title
            for n in db.scalars(select(NewsArticle).where(NewsArticle.url.like("%ex.com/%")))
        ]
        assert titles.count("金控獲利報導第 0 篇") == 2
        assert sum("新消息" in x for x in titles) == 1
        assert not {"iKnow", "太平洋新聞網"} & set(titles)
        assert jobs.crawl_industry_news(db).items == 0  # 再抓一次不會重複
