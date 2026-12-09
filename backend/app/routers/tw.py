"""台股籌碼（三大法人、融資融券）與除權息預告"""

from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.crawler import tw_chips, tw_dividends
from app.crawler.tw_market import _TAIPEI
from app.database import get_db
from app.i18n import tr
from app.schemas import (
    ChipPoint,
    ChipRankOut,
    ChipRankRow,
    ChipsOut,
    ChipSummaryOut,
    DividendEventOut,
)
from app.security import get_current_user
from app.services import chips as chips_svc
from app.services import sector

router = APIRouter(prefix="/api/tw", tags=["tw"], dependencies=[Depends(get_current_user)])


@router.get("/chips/top", response_model=ChipRankOut)
def chips_top(
    by: str = Query("total", pattern="^(foreign|trust|dealer|total)$"),
    side: str = Query("buy", pattern="^(buy|sell)$"),
    days: int = Query(1, ge=1, le=20),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """最近 days 個交易日的法人買賣超排行（張）"""
    dates, rows = chips_svc.top(db, by, side, days, limit)
    return ChipRankOut(by=by, side=side, dates=dates, rows=[ChipRankRow(**r) for r in rows])


@router.get("/chips/{symbol}", response_model=ChipsOut)
def chips_of(symbol: str, days: int = Query(60, ge=5, le=250), db: Session = Depends(get_db)):
    code = sector.tw_code(symbol) or symbol.strip().upper()
    if not code[:1].isdigit():
        raise HTTPException(status.HTTP_404_NOT_FOUND, tr("只有台股提供籌碼資料"))
    rows = tw_chips.series(db, code, days)
    s = chips_svc.summarize(rows)
    return ChipsOut(
        code=code,
        summary=ChipSummaryOut(**{k: v for k, v in vars(s).items() if k != "code"}) if s else None,
        series=[
            ChipPoint(
                date=r.date,
                foreign_lots=chips_svc.lots(r.foreign_net),
                trust_lots=chips_svc.lots(r.trust_net),
                dealer_lots=chips_svc.lots(r.dealer_net),
                total_lots=chips_svc.lots(r.total_net),
                margin_balance=r.margin_balance,
                margin_change=r.margin_change,
                short_balance=r.short_balance,
                short_change=r.short_change,
            )
            for r in rows
        ],
    )


def yahoo_symbol(code: str, market: str) -> str:
    return f"{code}.TWO" if market == "TPEx" else f"{code}.TW"


def taipei_today() -> date:
    return datetime.now(UTC).astimezone(_TAIPEI).date()


def event_out(ev, **extra) -> DividendEventOut:
    return DividendEventOut(
        code=ev.code,
        symbol=yahoo_symbol(ev.code, ev.market),
        name=ev.name,
        market=ev.market,
        ex_date=ev.ex_date,
        kind=ev.kind,
        cash_dividend=ev.cash_dividend,
        stock_dividend=ev.stock_dividend,
        **extra,
    )


@router.get("/dividends", response_model=list[DividendEventOut])
def dividends(days: int = Query(30, ge=1, le=120), db: Session = Depends(get_db)):
    """全市場未來 days 天的除權息預告"""
    today = taipei_today()
    return [
        event_out(e) for e in tw_dividends.events(db, None, today, today + timedelta(days=days))
    ]
