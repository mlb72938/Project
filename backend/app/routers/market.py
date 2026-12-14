from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.crawler import jobs, market, treasury
from app.database import SessionLocal, get_db
from app.errors import describe
from app.i18n import tk, tr
from app.models import CrawlRun, MarketIndicator, NewsArticle
from app.schemas import CrawlRunOut, ExpectationsOut, MarketOverview, NewsOut
from app.security import get_current_user
from app.services import prices

router = APIRouter(prefix="/api/market", tags=["market"], dependencies=[Depends(get_current_user)])

CATEGORY_ORDER = ["index", "rate", "volatility", "commodity", "fx", "crypto", "sector"]


def _highlights(rows: dict[str, MarketIndicator], spread: float | None, senti: float | None):
    out: list[str] = []
    for sym in ("^GSPC", "^TWII"):
        r = rows.get(sym)
        if r and r.change_1m is not None:
            out.append(
                tr(
                    "{name} 近一月 {month}，今年以來 {ytd}",
                    name=tr(r.name),
                    month=f"{r.change_1m * 100:+.2f}%",
                    ytd=f"{(r.change_ytd or 0) * 100:+.2f}%",
                )
            )
    vix = rows.get("^VIX")
    if vix:
        v = f"{vix.last:.1f}"
        out.append(
            tr("VIX {value}：市場情緒恐慌", value=v)
            if vix.last >= 30
            else tr("VIX {value}：市場情緒緊張", value=v)
            if vix.last >= 20
            else tr("VIX {value}：市場情緒平穩", value=v)
        )
    if spread is not None:
        v = f"{spread:+.2f}%"
        out.append(
            tr("殖利率曲線 10Y-3M = {value}：倒掛（歷史上常被視為衰退前兆）", value=v)
            if spread < 0
            else tr("殖利率曲線 10Y-3M = {value}：正斜率", value=v)
        )
    sectors = [r for r in rows.values() if r.category == "sector" and r.change_1m is not None]
    if sectors:
        sectors.sort(key=lambda r: r.change_1m, reverse=True)
        out.append(
            tr(
                "近一月最強產業：{best} {best_ret}；最弱：{worst} {worst_ret}",
                best=tr(sectors[0].name),
                best_ret=f"{sectors[0].change_1m * 100:+.1f}%",
                worst=tr(sectors[-1].name),
                worst_ret=f"{sectors[-1].change_1m * 100:+.1f}%",
            )
        )
    if senti is not None:
        tone = tk("偏多") if senti > 0.1 else tk("偏空") if senti < -0.1 else tk("中性")
        out.append(tr("近 3 日新聞情緒 {value}：{tone}", value=f"{senti:+.2f}", tone=tr(tone)))
    return out


@router.get("/overview", response_model=MarketOverview)
def overview(db: Session = Depends(get_db)):
    rows = {r.symbol: r for r in db.scalars(select(MarketIndicator))}
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    sym_order = {s: i for i, (s, *_) in enumerate([*market.INSTRUMENTS, *treasury.MATURITIES])}
    indicators = sorted(
        rows.values(), key=lambda r: (order.get(r.category, 99), sym_order.get(r.symbol, 99))
    )
    y10, m3 = rows.get("UST10Y"), rows.get("UST3M")
    spread = round(y10.last - m3.last, 3) if y10 and m3 else None
    recent = select(NewsArticle.sentiment).order_by(NewsArticle.id.desc()).limit(200).subquery()
    senti = db.scalar(select(func.avg(recent.c.sentiment)))
    senti = round(float(senti), 3) if senti is not None else None
    updated = max((r.updated_at for r in indicators), default=None)
    return MarketOverview(
        updated_at=updated,
        highlights=_highlights(rows, spread, senti),
        yield_spread_10y_3m=spread,
        news_sentiment=senti,
        indicators=indicators,
    )


@router.get("/news", response_model=list[NewsOut])
def news(
    category: str | None = Query(default=None, description="market / industry / symbol"),
    tag: str | None = Query(default=None, description="例如 半導體、AAPL"),
    q: str | None = Query(default=None, max_length=100, description="標題關鍵字"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(NewsArticle)
    if category:
        stmt = stmt.where(NewsArticle.category == category)
    if tag:
        stmt = stmt.where(
            NewsArticle.tag == tag.upper() if category == "symbol" else NewsArticle.tag == tag
        )
    if q:
        stmt = stmt.where(NewsArticle.title.ilike(f"%{q}%"))
    stmt = stmt.order_by(NewsArticle.published_at.desc().nulls_last(), NewsArticle.id.desc()).limit(
        limit
    )
    return db.scalars(stmt).all()


@router.get("/news/tags")
def news_tags(db: Session = Depends(get_db)) -> dict[str, list[str]]:
    rows = db.execute(
        select(NewsArticle.category, NewsArticle.tag).group_by(
            NewsArticle.category, NewsArticle.tag
        )
    ).all()
    out: dict[str, list[str]] = {}
    for cat, tag in rows:
        out.setdefault(cat, []).append(tag)
    return {k: sorted(v) for k, v in out.items()}


@router.get("/expectations/{symbol}", response_model=ExpectationsOut)
def expectations(symbol: str, db: Session = Depends(get_db)):
    try:
        snap = market.fetch_expectations(db, symbol)
    except Exception as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            tr("分析師資料暫時無法取得：{detail}", detail=describe(exc)),
        ) from exc
    return ExpectationsOut(
        symbol=snap.symbol, data_source=snap.data_source, fetched_at=snap.fetched_at, data=snap.data
    )


def _crawl_in_background(symbol: str | None) -> None:
    with SessionLocal() as db:
        if symbol:
            asset = prices.get_asset(db, symbol)
            name = asset.name.replace("(Demo)", "").strip() if asset else ""
            jobs.crawl_symbol_news(db, symbol, name)
        else:
            jobs.run_all(db)


@router.post("/crawl", status_code=status.HTTP_202_ACCEPTED)
def trigger_crawl(background: BackgroundTasks, symbol: str | None = None):
    """手動觸發爬蟲（背景執行）。帶 symbol 只抓該商品新聞。"""
    background.add_task(_crawl_in_background, symbol)
    return {"status": "accepted", "symbol": symbol}


@router.get("/crawl-runs", response_model=list[CrawlRunOut])
def crawl_runs(limit: int = Query(default=30, ge=1, le=200), db: Session = Depends(get_db)):
    return db.scalars(select(CrawlRun).order_by(CrawlRun.id.desc()).limit(limit)).all()
