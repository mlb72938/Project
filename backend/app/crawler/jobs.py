"""爬蟲工作：每個工作都會寫一筆 CrawlRun 方便觀察執行狀況。"""

import logging
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import (
    etf,
    feeds,
    holdings,
    market,
    sentiment,
    treasury,
    tw_chips,
    tw_dividends,
    tw_market,
    twse,
)
from app.errors import describe
from app.i18n import DEFAULT, tk, tr, use_lang
from app.models import (
    Asset,
    CrawlRun,
    EtfProfile,
    Holding,
    NewsArticle,
    PriceBar,
    TwSecurity,
    WatchlistItem,
)
from app.services import prices

logger = logging.getLogger(__name__)

MARKET_QUERIES = [
    (tk("台股"), "台股 大盤 when:3d", "zh"),
    (tk("美股"), "美股 華爾街 when:3d", "zh"),
    (tk("總經"), "Fed 利率 通膨 CPI when:7d", "zh"),
    ("Global", "stock market today when:2d", "en"),
    (tk("日股"), "日経平均 株式市場 when:3d", "ja"),
]

INDUSTRY_TOPICS = [
    (tk("半導體"), "半導體 產業 趨勢 when:7d"),
    ("AI", "AI 伺服器 產業 when:7d"),
    (tk("電動車"), "電動車 產業 when:7d"),
    (tk("金融"), "金控 銀行 獲利 when:7d"),
    (tk("生技醫療"), "生技 醫療 產業 when:7d"),
    (tk("能源"), "原油 能源 產業 when:7d"),
    (tk("航運"), "航運 運價 when:7d"),
]


class PartialCrawl(Exception):
    """只完成一部分：已抓到的資料照常保留，訊息列出沒完成的項目與原因"""

    def __init__(self, items: int, message: str):
        super().__init__(message)
        self.items = items


def _run(db: Session, job: str, fn: Callable[[], int]) -> CrawlRun:
    run = CrawlRun(job=job, started_at=datetime.now(UTC))
    db.add(run)
    db.commit()
    try:
        with use_lang(DEFAULT):  # 存檔的訊息一律中文，顯示時再依語言翻譯
            run.items = fn()
        run.status = "success"
    except PartialCrawl as exc:
        db.rollback()
        logger.warning("爬蟲工作 %s 部分完成：%s", job, exc)
        run.items, run.status, run.error = exc.items, "partial", str(exc)[:2000]
    except Exception as exc:
        db.rollback()
        logger.exception("爬蟲工作 %s 失敗", job)
        with use_lang(DEFAULT):
            run.status, run.error = "failed", describe(exc)[:2000]
    run.finished_at = datetime.now(UTC)
    db.commit()
    return run


def _utc(t: datetime) -> datetime:
    """SQLite 讀回來的時間沒有時區"""
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _title_key(title: str) -> str:
    """比對標題用：忽略全形半形、大小寫與空白的差異"""
    return "".join(unicodedata.normalize("NFKC", title).casefold().split())


# 產業新聞的標題規則：同主題在這段時間內的相同標題視為轉載（與搜尋範圍 when:7d 相同）；
# 太短的標題沒有內容，多半是網站或分類名稱（例如「iKnow」「媒體新聞」）
SAME_TITLE_DAYS = timedelta(days=7)
MIN_TITLE_CHARS = 6


def drop_repeated_titles(db: Session, items: list[dict], category: str, tag: str) -> list[dict]:
    """去掉沒有內容的標題，以及同主題已經有的標題（不同媒體轉載、同一篇有多個網址）"""
    now = datetime.now(UTC)
    seen: dict[str, list[datetime]] = {}
    for title, published in db.execute(
        select(NewsArticle.title, NewsArticle.published_at).where(
            NewsArticle.category == category, NewsArticle.tag == tag
        )
    ):
        seen.setdefault(_title_key(title), []).append(_utc(published or now))
    out = []
    for it in items:
        key, published = _title_key(it["title"]), _utc(it.get("published_at") or now)
        if len(key) < MIN_TITLE_CHARS or key == _title_key(it["source"]):
            continue
        times = seen.setdefault(key, [])
        if any(abs(published - t) <= SAME_TITLE_DAYS for t in times):
            continue
        times.append(published)
        out.append(it)
    return out


def save_articles(db: Session, items: list[dict], category: str, tag: str) -> int:
    if not items:
        return 0
    urls = [i["url"] for i in items]
    existing = set(db.scalars(select(NewsArticle.url).where(NewsArticle.url.in_(urls))))
    cutoff = _news_cutoff()
    added = 0
    for it in items:
        if it["url"] in existing:
            continue
        published = it.get("published_at")
        if published is not None and published < cutoff:  # 超過保留天數的舊新聞（RSS 偶爾回傳）
            continue
        existing.add(it["url"])
        db.add(
            NewsArticle(
                **it,
                category=category,
                tag=tag[:50],
                sentiment=sentiment.score(f"{it['title']} {it['summary']}"),
            )
        )
        added += 1
    db.commit()
    return added


Query = tuple[str, str, str]  # 標籤、搜尋詞、語言


def _crawl_queries(
    queries: list[Query], save: Callable[[str, list[dict]], int], limit: int = 30
) -> int:
    """逐一查詢並存檔。有查詢沒完成時拋出例外，訊息依序列出「標籤：原因」（missed_tags 會讀回來）"""
    total, errors = 0, []
    limited = False
    for tag, q, lang in queries:
        if limited:  # 主機已暫停，其餘查詢不送出
            errors.append(f"{tag}：{tr('未送出（來源暫停中）')}")
            continue
        try:
            total += save(tag, feeds.fetch_feed(feeds.google_news_url(q, lang), limit=limit))
        except feeds.RateLimited as exc:
            errors.append(f"{tag}：{exc}")
            limited = True
        except Exception as exc:
            errors.append(f"{tag}：{describe(exc)}")
    if not errors:
        return total
    message = "；".join(errors)
    if len(errors) == len(queries):
        raise RuntimeError(message)
    raise PartialCrawl(total, message)


def missed_tags(run: CrawlRun | None) -> set[str]:
    """上一輪沒完成的標籤：從 _crawl_queries 寫下的「標籤：原因；標籤：原因」讀回"""
    if run is None or run.status not in ("partial", "failed"):
        return set()
    return {seg.split("：", 1)[0] for seg in run.error.split("；") if "：" in seg}


def _last_run(db: Session, job: str) -> CrawlRun | None:
    return db.scalar(
        select(CrawlRun)
        .where(CrawlRun.job == job, CrawlRun.status != "running")
        .order_by(CrawlRun.id.desc())
        .limit(1)
    )


def _missed_first(queries: list[Query], missed: set[str]) -> list[Query]:
    """上一輪漏掉的排前面：順序固定時，被限流總是漏掉排在最後的幾個"""
    return sorted(queries, key=lambda q: q[0] not in missed)


def crawl_market_news(db: Session) -> CrawlRun:
    queries = _missed_first(MARKET_QUERIES, missed_tags(_last_run(db, "market_news")))
    return _run(
        db,
        "market_news",
        lambda: _crawl_queries(queries, lambda tag, items: save_articles(db, items, "market", tag)),
    )


INDUSTRY_NEWS_HOURS = 2  # 產業新聞變化較慢，每 2 小時一次（減少 Google News 429）
# Google News 依相關性排序，較新的文章可能排在後面；一次最多回傳 100 筆，全部處理
INDUSTRY_LIMIT = 100


def crawl_industry_news(db: Session) -> CrawlRun:
    queries: list[Query] = [(tag, q, "zh") for tag, q in INDUSTRY_TOPICS]
    last = _last_run(db, "industry_news")
    missed = missed_tags(last)
    queries = _missed_first(queries, missed)
    if last and last.status == "partial":
        age = datetime.now(UTC) - _utc(last.started_at)
        if age < timedelta(hours=INDUSTRY_NEWS_HOURS):  # 其他主題剛更新過，只補漏掉的
            queries = [q for q in queries if q[0] in missed] or queries

    def save(tag: str, items: list[dict]) -> int:
        return save_articles(db, drop_repeated_titles(db, items, "industry", tag), "industry", tag)

    return _run(db, "industry_news", lambda: _crawl_queries(queries, save, INDUSTRY_LIMIT))


def crawl_symbol_news(db: Session, symbol: str, name: str = "") -> CrawlRun:
    def work() -> int:
        sym = symbol.upper()
        items: list[dict] = []
        if not sym.endswith(".TW") and not sym.endswith(".TWO"):
            try:
                items += feeds.fetch_feed(feeds.yahoo_finance_url(sym), limit=20)
            except Exception as exc:
                logger.warning("Yahoo RSS %s 失敗：%s", sym, exc)
        code = sym.split(".")[0]
        if sym.endswith(".T"):  # 東證：日文新聞；yfinance 只有英文名稱，以代號搜尋較準
            query, lang = f"{code} 株価 when:14d", "ja"
        else:
            # 台股用證交所的中文簡稱（yfinance 是英文法定名稱，搜中文新聞會混入不相關的結果）
            tw = db.get(TwSecurity, code) if sym.endswith((".TW", ".TWO")) else None
            label = (tw.name if tw and tw.name else "") or name or code
            query, lang = f"{label} 股票 when:14d", "zh"
        items += feeds.fetch_feed(feeds.google_news_url(query, lang), limit=20)
        return save_articles(db, items, "symbol", sym)

    return _run(db, f"symbol_news:{symbol.upper()}", work)


SYMBOL_NEWS_HOURS = 6
SYMBOL_NEWS_PER_ROUND = 10


def symbol_news_due(db: Session, assets: list[Asset], now: datetime | None = None) -> list[Asset]:
    """個股新聞輪流更新：距上次成功超過 SYMBOL_NEWS_HOURS 小時才更新，
    最久沒更新的優先，每輪最多 SYMBOL_NEWS_PER_ROUND 檔"""
    now = now or datetime.now(UTC)
    last = dict(
        db.execute(
            select(CrawlRun.job, func.max(CrawlRun.started_at))
            .where(CrawlRun.job.like("symbol_news:%"), CrawlRun.status == "success")
            .group_by(CrawlRun.job)
        ).all()
    )

    def age(a: Asset) -> float:
        t = last.get(f"symbol_news:{a.symbol.upper()}")
        if t is None:
            return float("inf")
        t = t if t.tzinfo else t.replace(tzinfo=UTC)
        return (now - t).total_seconds()

    due_ = [a for a in assets if age(a) >= SYMBOL_NEWS_HOURS * 3600]
    return sorted(due_, key=age, reverse=True)[:SYMBOL_NEWS_PER_ROUND]


PRICE_REFRESH_PER_ROUND = 15
# 官方已公布較新的收盤價、但我們還沒有那一天時，不等 STALE_AFTER 就更新；
# 來源可能還沒有資料，所以同一檔至少間隔這麼久才再試
MISSING_DAY_RETRY = timedelta(hours=2)


def refresh_watched_prices(db: Session, limit: int = PRICE_REFRESH_PER_ROUND) -> CrawlRun:
    """觀察清單與持倉的商品：行情超過 prices.STALE_AFTER 就更新，最久沒更新的優先。

    觀察清單與投資組合頁只讀資料庫（逐檔連線太慢），沒有人打開個股頁的商品就靠這裡更新。
    台股另外比對官方收盤日期：少了最新一天的也更新。
    """

    def work() -> int:
        now = datetime.now(UTC)
        stale = now - prices.STALE_AFTER
        # 包在兩層子查詢裡，要明確指定對應外層的商品；否則會變成所有商品中最新的日期
        last_bar = (
            select(func.max(PriceBar.date))
            .where(PriceBar.asset_id == Asset.id)
            .correlate(Asset)
            .scalar_subquery()
        )
        missing_day = (
            select(TwSecurity.code)
            .where(
                Asset.symbol.in_([TwSecurity.code + ".TW", TwSecurity.code + ".TWO"]),
                TwSecurity.close.is_not(None),
                TwSecurity.quote_date > last_bar,
            )
            .exists()
        )
        held = select(Holding.asset_id)
        watched = select(WatchlistItem.asset_id)
        pending = db.scalars(
            select(Asset)
            .where(
                Asset.id.in_(watched) | Asset.id.in_(held),
                Asset.updated_at.is_(None)
                | (Asset.updated_at < stale)
                | ((Asset.updated_at < now - MISSING_DAY_RETRY) & missing_day),
            )
            .order_by(Asset.updated_at.asc().nulls_first())
            .limit(limit)
        ).all()
        n, errors = 0, []
        for asset in pending:
            try:
                prices.refresh_prices(db, asset)
                n += 1
            except Exception as exc:  # noqa: BLE001 - 單檔失敗不影響其他商品
                db.rollback()
                errors.append(f"{asset.symbol}：{describe(exc)}")
                logger.warning("%s 行情更新失敗：%s", asset.symbol, exc)
        if errors and n == 0:
            raise RuntimeError("；".join(errors)[:2000])
        return n

    return _run(db, "watched_prices", work)


INTERRUPTED_AFTER = timedelta(hours=1)


def close_interrupted_runs(db: Session) -> int:
    """行程在完成前結束（重新部署、主機暫停）留下的「執行中」紀錄改成失敗"""
    runs = db.scalars(
        select(CrawlRun).where(
            CrawlRun.status == "running",
            CrawlRun.started_at < datetime.now(UTC) - INTERRUPTED_AFTER,
        )
    ).all()
    for run in runs:
        run.status = "failed"
        run.error = tk("爬蟲中斷：行程在完成前結束（例如重新部署或主機暫停）")
        run.finished_at = run.finished_at or datetime.now(UTC)
    db.commit()
    return len(runs)


def refresh_market_overview(db: Session) -> CrawlRun:
    return _run(db, "market_overview", lambda: market.refresh_overview(db))


def refresh_treasury_yields(db: Session) -> CrawlRun:
    return _run(db, "treasury_yields", lambda: treasury.refresh(db))


def _news_cutoff() -> datetime:
    return datetime.now(UTC) - timedelta(days=get_settings().news_retention_days)


def purge_old_news(db: Session) -> int:
    """抓取或發布超過保留天數的新聞（RSS 偶爾回傳幾個月前的文章）"""
    cutoff = _news_cutoff()
    res = db.execute(
        delete(NewsArticle).where(
            (NewsArticle.fetched_at < cutoff) | (NewsArticle.published_at < cutoff)
        )
    )
    db.commit()
    return res.rowcount or 0


RUN_RETENTION_DAYS = 30


def purge_old_runs(db: Session, now: datetime | None = None) -> int:
    """清除超過保留天數的爬蟲執行紀錄。

    每個工作最後一筆與最後一次成功的紀錄一律保留：排程（due）、系統狀態頁與
    「多久沒成功」指標都靠它們，每週的評分回測和停用很久的工作也不會因此被當成從沒跑過。
    """
    cutoff = (now or datetime.now(UTC)) - timedelta(days=RUN_RETENTION_DAYS)
    last = select(func.max(CrawlRun.id)).group_by(CrawlRun.job)
    last_ok = (
        select(func.max(CrawlRun.id)).where(CrawlRun.status == "success").group_by(CrawlRun.job)
    )
    res = db.execute(
        delete(CrawlRun).where(
            CrawlRun.started_at < cutoff, CrawlRun.id.not_in(last), CrawlRun.id.not_in(last_ok)
        )
    )
    db.commit()
    return res.rowcount or 0


def watched_assets(db: Session) -> list[Asset]:
    """所有使用者觀察清單中的商品（去重）"""
    return list(
        db.scalars(
            select(Asset).join(WatchlistItem).group_by(Asset.id).order_by(func.count().desc())
        )
    )


def refresh_etf_profiles(db: Session) -> CrawlRun:
    """更新觀察清單中的 ETF 與已知 ETF 的成分股（超過 etf_refresh_hours 才重抓）"""

    def work() -> int:
        symbols = {a.symbol for a in watched_assets(db) if a.asset_type == "etf"}
        symbols |= {p.symbol for p in db.scalars(select(EtfProfile)) if p.holdings}
        n = 0
        for sym in sorted(symbols)[:40]:
            try:
                etf.get_profile(db, sym)
                n += 1
            except Exception as exc:
                db.rollback()
                logger.warning("ETF %s 更新失敗：%s", sym, exc)
        return n

    return _run(db, "etf_profiles", work)


def reclassify_assets(db: Session, limit: int = 50) -> CrawlRun:
    """重新抓取類型尚未由資料來源判斷的商品（舊版手動選類型留下的資料），讓類型自動修正。"""

    def work() -> int:
        stale = datetime.now(UTC) - prices.STALE_AFTER
        pending = db.scalars(
            select(Asset)
            .where(
                Asset.type_source != "auto",
                Asset.data_source != "demo",
                (Asset.updated_at.is_(None)) | (Asset.updated_at < stale),
            )
            .limit(limit)
        ).all()
        n = 0
        for asset in pending:
            try:
                prices.refresh_prices(db, asset)
                n += asset.type_source == "auto"
            except Exception as exc:
                db.rollback()
                logger.warning("%s 類型更新失敗：%s", asset.symbol, exc)
        return n

    return _run(db, "reclassify_assets", work)


TAIPEI = ZoneInfo("Asia/Taipei")
# 台股收盤後的資料更新時點：證交所與多數投信約 17:00 前公布，部分投信較晚
AFTER_CLOSE = (time(17, 30), time(20, 30))


def due(
    db: Session,
    job: str,
    every_hours: float,
    now: datetime | None = None,
    after_close: bool = False,
) -> bool:
    """距上次成功超過 every_hours；after_close=True（台股每日資料）時，
    平日過了收盤後的更新時點、但之後還沒成功跑過也算到期"""
    last = db.scalar(
        select(func.max(CrawlRun.started_at)).where(
            CrawlRun.job == job, CrawlRun.status == "success"
        )
    )
    if last is None:
        return True
    last = last if last.tzinfo else last.replace(tzinfo=UTC)
    now = now or datetime.now(UTC)
    if now - last >= timedelta(hours=every_hours):
        return True
    if not after_close:
        return False
    local = now.astimezone(TAIPEI)
    if local.weekday() >= 5:
        return False
    for t in AFTER_CLOSE:
        checkpoint = datetime.combine(local.date(), t, TAIPEI)
        if local >= checkpoint > last:
            return True
    return False


def tw_etf_info_due(db: Session) -> bool:
    return due(db, "tw_etf_info", get_settings().tw_etf_refresh_hours, after_close=True)


def refresh_tw_etf_info(db: Session) -> CrawlRun:
    """台股 ETF 官方資料（TWSE / TPEx）：淨值、折溢價、規模、受益人數、配息、基金類型、當日申贖"""
    return _run(db, "tw_etf_info", lambda: twse.refresh(db))


def refresh_tw_securities(db: Session) -> CrawlRun:
    """上市櫃證券的交易簡稱、收盤價、產業別（ETF 名稱、持股市值、產業評分用）"""
    return _run(db, "tw_securities", lambda: tw_market.refresh_securities(db))


def refresh_tw_industry_index(db: Session) -> CrawlRun:
    """TWSE 產業類股指數：寫入最新一天，並逐步回補約 2 年的歷史（每輪 25 天）"""
    return _run(db, "tw_industry_index", lambda: tw_market.refresh_industry_indices(db, 25))


def refresh_tw_chips(db: Session) -> CrawlRun:
    """台股三大法人買賣超與融資融券（上市回補約 3 個月）"""
    return _run(db, "tw_chips", lambda: tw_chips.refresh(db))


def refresh_tw_dividends(db: Session) -> CrawlRun:
    """台股除權息預告（含 ETF 收益分配）"""
    return _run(db, "tw_dividends", lambda: tw_dividends.refresh(db))


def refresh_rating_calibration(db: Session) -> CrawlRun:
    """評分回測：各面向分數對未來報酬的預測力（每週一次，只讀快取的行情）"""
    from app.services import calibration

    return _run(db, "rating_calibration", lambda: calibration.refresh(db))


def tw_etf_codes(db: Session) -> list[str]:
    """觀察清單與投資組合中的台股 ETF 代號"""
    held = select(Asset).join(Holding).group_by(Asset.id)
    assets = {a.id: a for a in [*watched_assets(db), *db.scalars(held)]}.values()
    return sorted(
        {
            a.symbol.split(".")[0]
            for a in assets
            if a.asset_type == "etf" and twse.tw_symbol(a.symbol)
        }
    )


def refresh_etf_holdings(db: Session) -> CrawlRun:
    """台股 ETF 持股張數（向各投信抓取全基金持股）：觀察清單與持倉中的 ETF，
    加上所有投信支援的主動式 ETF（「主動式 ETF 經理人動向」需要每天的持股變化）"""
    from app.services.holdings import active_etf_codes

    codes = list(dict.fromkeys([*tw_etf_codes(db)[:40], *active_etf_codes(db)[:40]]))
    return _run(db, "etf_holdings", lambda: holdings.refresh(db, codes))


def run_all(db: Session) -> list[CrawlRun]:
    if n := close_interrupted_runs(db):
        logger.warning("%d 筆爬蟲紀錄停在執行中（行程中斷），已改為失敗", n)
    runs = [reclassify_assets(db)]  # 先修正類型，後面的 ETF 更新才會包含被誤記成股票的 ETF
    # 先更新交易簡稱，ETF 官方資料才會用到正確名稱
    if due(db, "tw_securities", 12, after_close=True):
        runs.append(refresh_tw_securities(db))
    if tw_etf_info_due(db):
        runs.append(refresh_tw_etf_info(db))
    # 歷史還沒補齊時每輪都跑（每輪補 25 天），補齊後每 6 小時與收盤後更新
    backfilling = get_settings().market_data_provider != "demo" and tw_market.missing_days(db)
    if due(db, "tw_industry_index", 6, after_close=True) or backfilling:
        runs.append(refresh_tw_industry_index(db))
    # 籌碼在產業指數之後：上市回補以產業指數的日期為交易日曆
    if due(db, "tw_chips", 6, after_close=True) or tw_chips.pending(db):
        runs.append(refresh_tw_chips(db))
    if due(db, "tw_dividends", 12, after_close=True):
        runs.append(refresh_tw_dividends(db))
    if due(db, "treasury_yields", 3):  # 每個交易日只公布一次
        runs.append(refresh_treasury_yields(db))
    runs += [refresh_market_overview(db), refresh_watched_prices(db), crawl_market_news(db)]
    if due(db, "industry_news", INDUSTRY_NEWS_HOURS):
        runs.append(crawl_industry_news(db))
    runs.append(refresh_etf_profiles(db))
    if due(db, "etf_holdings", 12, after_close=True):
        runs.append(refresh_etf_holdings(db))
    if due(db, "rating_calibration", 24 * 7):
        runs.append(refresh_rating_calibration(db))
    # Google News 暫停中（429）就整批略過，不產生一串失敗紀錄
    if not feeds.cooldown_remaining("news.google.com"):
        for asset in symbol_news_due(db, watched_assets(db)):
            clean_name = asset.name.replace("(Demo)", "").strip()
            runs.append(crawl_symbol_news(db, asset.symbol, clean_name))
    purged, purged_runs = purge_old_news(db), purge_old_runs(db)
    logger.info(
        "爬蟲完成：%s；清除舊新聞 %d 筆、舊執行紀錄 %d 筆",
        ", ".join(f"{r.job}={r.status}({r.items})" for r in runs),
        purged,
        purged_runs,
    )
    return runs
