"""爬蟲工作：每個工作都會寫一筆 CrawlRun 方便觀察執行狀況。"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import etf, feeds, holdings, market, sentiment, tw_market, twse
from app.models import Asset, CrawlRun, EtfProfile, Holding, NewsArticle, WatchlistItem
from app.services import prices

logger = logging.getLogger(__name__)

MARKET_QUERIES = [
    ("台股", "台股 大盤 when:3d", "zh"),
    ("美股", "美股 華爾街 when:3d", "zh"),
    ("總經", "Fed 利率 通膨 CPI when:7d", "zh"),
    ("Global", "stock market today when:2d", "en"),
]

INDUSTRY_TOPICS = [
    ("半導體", "半導體 產業 趨勢 when:7d"),
    ("AI", "AI 伺服器 產業 when:7d"),
    ("電動車", "電動車 產業 when:7d"),
    ("金融", "金控 銀行 獲利 when:7d"),
    ("生技醫療", "生技 醫療 產業 when:7d"),
    ("能源", "原油 能源 產業 when:7d"),
    ("航運", "航運 運價 when:7d"),
]


def _run(db: Session, job: str, fn: Callable[[], int]) -> CrawlRun:
    run = CrawlRun(job=job, started_at=datetime.now(UTC))
    db.add(run)
    db.commit()
    try:
        run.items = fn()
        run.status = "success"
    except Exception as exc:
        db.rollback()
        logger.exception("爬蟲工作 %s 失敗", job)
        run.status, run.error = "failed", str(exc)[:2000]
    run.finished_at = datetime.now(UTC)
    db.commit()
    return run


def save_articles(db: Session, items: list[dict], category: str, tag: str) -> int:
    if not items:
        return 0
    urls = [i["url"] for i in items]
    existing = set(db.scalars(select(NewsArticle.url).where(NewsArticle.url.in_(urls))))
    added = 0
    for it in items:
        if it["url"] in existing:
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


def _crawl_queries(db: Session, category: str, queries: list[tuple[str, str, str]]) -> int:
    total, errors = 0, []
    for tag, q, lang in queries:
        try:
            total += save_articles(
                db, feeds.fetch_feed(feeds.google_news_url(q, lang)), category, tag
            )
        except Exception as exc:
            errors.append(f"{tag}: {exc}")
    if errors and total == 0:
        raise RuntimeError("; ".join(errors))
    return total


def crawl_market_news(db: Session) -> CrawlRun:
    return _run(db, "market_news", lambda: _crawl_queries(db, "market", MARKET_QUERIES))


def crawl_industry_news(db: Session) -> CrawlRun:
    queries = [(tag, q, "zh") for tag, q in INDUSTRY_TOPICS]
    return _run(db, "industry_news", lambda: _crawl_queries(db, "industry", queries))


def crawl_symbol_news(db: Session, symbol: str, name: str = "") -> CrawlRun:
    def work() -> int:
        sym = symbol.upper()
        items: list[dict] = []
        if not sym.endswith(".TW") and not sym.endswith(".TWO"):
            try:
                items += feeds.fetch_feed(feeds.yahoo_finance_url(sym), limit=20)
            except Exception as exc:
                logger.warning("Yahoo RSS %s 失敗：%s", sym, exc)
        query = f"{name or sym.split('.')[0]} 股票 when:14d"
        items += feeds.fetch_feed(feeds.google_news_url(query), limit=20)
        return save_articles(db, items, "symbol", sym)

    return _run(db, f"symbol_news:{symbol.upper()}", work)


def refresh_market_overview(db: Session) -> CrawlRun:
    return _run(db, "market_overview", lambda: market.refresh_overview(db))


def purge_old_news(db: Session) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=get_settings().news_retention_days)
    res = db.execute(delete(NewsArticle).where(NewsArticle.fetched_at < cutoff))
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


def due(db: Session, job: str, every_hours: float, now: datetime | None = None) -> bool:
    """距上次成功超過 every_hours，或今天（平日）已過收盤後的更新時點、但之後還沒成功跑過"""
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
    local = now.astimezone(TAIPEI)
    if local.weekday() >= 5:
        return False
    for t in AFTER_CLOSE:
        checkpoint = datetime.combine(local.date(), t, TAIPEI)
        if local >= checkpoint > last:
            return True
    return False


def tw_etf_info_due(db: Session) -> bool:
    return due(db, "tw_etf_info", get_settings().tw_etf_refresh_hours)


def refresh_tw_etf_info(db: Session) -> CrawlRun:
    """台股 ETF 官方資料（TWSE / TPEx）：淨值、折溢價、規模、受益人數、配息、基金類型、當日申贖"""
    return _run(db, "tw_etf_info", lambda: twse.refresh(db))


def refresh_tw_securities(db: Session) -> CrawlRun:
    """上市櫃證券的交易簡稱、收盤價、產業別（ETF 名稱、持股市值、產業評分用）"""
    return _run(db, "tw_securities", lambda: tw_market.refresh_securities(db))


def refresh_tw_industry_index(db: Session) -> CrawlRun:
    """TWSE 產業類股指數：寫入最新一天，並逐步回補約 3 個月的歷史"""
    return _run(db, "tw_industry_index", lambda: tw_market.refresh_industry_indices(db, 25))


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
    """台股 ETF 持股張數（向各投信抓取全基金持股）"""
    return _run(db, "etf_holdings", lambda: holdings.refresh(db, tw_etf_codes(db)[:40]))


def run_all(db: Session) -> list[CrawlRun]:
    runs = [reclassify_assets(db)]  # 先修正類型，後面的 ETF 更新才會包含被誤記成股票的 ETF
    if due(db, "tw_securities", 12):  # 先更新交易簡稱，ETF 官方資料才會用到正確名稱
        runs.append(refresh_tw_securities(db))
    if tw_etf_info_due(db):
        runs.append(refresh_tw_etf_info(db))
    if due(db, "tw_industry_index", 6):
        runs.append(refresh_tw_industry_index(db))
    runs += [
        refresh_market_overview(db),
        crawl_market_news(db),
        crawl_industry_news(db),
        refresh_etf_profiles(db),
    ]
    if due(db, "etf_holdings", 12):
        runs.append(refresh_etf_holdings(db))
    for asset in watched_assets(db)[:30]:
        clean_name = asset.name.replace("(Demo)", "").strip()
        runs.append(crawl_symbol_news(db, asset.symbol, clean_name))
    purged = purge_old_news(db)
    logger.info(
        "爬蟲完成：%s；清除舊新聞 %d 筆",
        ", ".join(f"{r.job}={r.status}({r.items})" for r in runs),
        purged,
    )
    return runs
