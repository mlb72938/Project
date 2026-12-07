"""台股籌碼分析：三大法人買賣超、融資融券的彙總、排行與評分面向。

單位：資料庫存「股」（法人）與「張」（資券）；對外一律換成張（1 張 = 1,000 股）。
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.crawler import tw_chips
from app.models import TwChip, TwSecurity

LOT = 1000
WINDOW = 20


def lots(shares: int | None) -> float | None:
    return None if shares is None else shares / LOT


def _streak(values: list[int | None]) -> int:
    """最近連續買超（正）或賣超（負）的天數；最新一天為 0 或缺值時回傳 0"""
    n, sign = 0, 0
    for v in reversed(values):
        if not v:
            break
        s = 1 if v > 0 else -1
        if sign and s != sign:
            break
        sign, n = s, n + 1
    return n * sign


@dataclass
class Summary:
    code: str
    as_of: date | None
    days: int  # 實際有資料的交易日數（最多 WINDOW）
    foreign_lots: float | None
    trust_lots: float | None
    dealer_lots: float | None
    total_lots: float | None
    foreign_5d_lots: float | None
    trust_5d_lots: float | None
    foreign_streak: int
    trust_streak: int
    margin_balance: int | None
    margin_change_pct: float | None  # 近 WINDOW 日融資餘額變化
    short_balance: int | None
    short_margin_ratio: float | None  # 券資比


def summarize(rows: list[TwChip]) -> Summary | None:
    if not rows:
        return None
    rows = rows[-WINDOW:]

    def total(field: str, n: int = WINDOW) -> float | None:
        vals = [getattr(r, field) for r in rows[-n:] if getattr(r, field) is not None]
        return lots(sum(vals)) if vals else None

    margins = [r for r in rows if r.margin_balance is not None]
    margin_pct = None
    if len(margins) >= 2 and margins[0].margin_balance:
        margin_pct = margins[-1].margin_balance / margins[0].margin_balance - 1
    last_m = margins[-1] if margins else None
    ratio = None
    if last_m and last_m.margin_balance and last_m.short_balance is not None:
        ratio = last_m.short_balance / last_m.margin_balance
    return Summary(
        code=rows[-1].code,
        as_of=rows[-1].date,
        days=len(rows),
        foreign_lots=total("foreign_net"),
        trust_lots=total("trust_net"),
        dealer_lots=total("dealer_net"),
        total_lots=total("total_net"),
        foreign_5d_lots=total("foreign_net", 5),
        trust_5d_lots=total("trust_net", 5),
        foreign_streak=_streak([r.foreign_net for r in rows]),
        trust_streak=_streak([r.trust_net for r in rows]),
        margin_balance=last_m.margin_balance if last_m else None,
        margin_change_pct=margin_pct,
        short_balance=last_m.short_balance if last_m else None,
        short_margin_ratio=ratio,
    )


def summary(db: Session, code: str) -> Summary | None:
    return summarize(tw_chips.series(db, code, WINDOW))


def top(
    db: Session, by: str = "total", side: str = "buy", days: int = 1, limit: int = 20
) -> tuple[list[date], list[dict]]:
    """最近 days 個交易日的法人買賣超排行（依張數），附收盤價估算金額"""
    col = getattr(TwChip, f"{by}_net")
    dates = list(
        db.scalars(
            select(TwChip.date)
            .where(col.is_not(None))
            .group_by(TwChip.date)
            .order_by(TwChip.date.desc())
            .limit(days)
        )
    )
    if not dates:
        return [], []
    net = func.sum(col).label("net")
    order = net.desc() if side == "buy" else net.asc()
    rows = db.execute(
        select(TwChip.code, net)
        .where(TwChip.date.in_(dates), col.is_not(None))
        .group_by(TwChip.code)
        .having(net > 0 if side == "buy" else net < 0)
        .order_by(order)
        .limit(limit)
    ).all()
    secs = {
        s.code: s
        for s in db.scalars(select(TwSecurity).where(TwSecurity.code.in_([c for c, _ in rows])))
    }
    out = []
    for code, n in rows:
        n = int(n)  # PostgreSQL 的 SUM(bigint) 回傳 Decimal
        sec = secs.get(code)
        close = sec.close if sec else None
        out.append(
            {
                "code": code,
                "name": sec.name if sec else "",
                "market": sec.market if sec else "",
                "lots": n / LOT,
                "close": close,
                "amount": n * close if close else None,
            }
        )
    return sorted(dates), out
