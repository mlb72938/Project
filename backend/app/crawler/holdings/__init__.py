"""台股 ETF 持股張數：向各投信抓取全基金持股（股數），驗證後存成每日快照。

快照只記股數（不存比例）；權重由「股數 × 收盤價」換算（見 app/services/holdings.py）。
"""

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import validate
from app.crawler.holdings.adapters import adapter_for, unsupported_reason
from app.crawler.holdings.base import Snapshot
from app.errors import describe
from app.models import EtfHoldingLine, EtfHoldingSnapshot, TwEtfFlow, TwEtfInfo, TwSecurity

logger = logging.getLogger(__name__)


def _info_label(info: TwEtfInfo | None) -> tuple[str, str]:
    return (info.issuer or "", info.name or "") if info else ("", "")


def supported(db: Session, code: str) -> tuple[bool, str]:
    issuer, name = _info_label(db.get(TwEtfInfo, code))
    if adapter_for(code, issuer, name):
        return True, ""
    return False, unsupported_reason(issuer, name)


def store(db: Session, snap: Snapshot, today: date) -> bool:
    """驗證並寫入快照；有 error 時不寫入（保留舊資料）。回傳是否寫入。"""
    info = db.get(TwEtfInfo, snap.code)
    prev = db.scalar(
        select(EtfHoldingSnapshot)
        .where(EtfHoldingSnapshot.code == snap.code, EtfHoldingSnapshot.as_of < snap.as_of)
        .order_by(EtfHoldingSnapshot.as_of.desc())
        .limit(1)
    )
    prev_count = sum(1 for x in prev.lines if x.kind == "stock") if prev else None
    stock_codes = [x.code for x in snap.lines if x.kind == "stock"]
    closes = dict(
        db.execute(
            select(TwSecurity.code, TwSecurity.close).where(TwSecurity.code.in_(stock_codes))
        ).all()
    )
    stock_value = (
        sum(x.shares * closes[x.code] for x in snap.lines if closes.get(x.code)) if closes else None
    )
    units = snap.total_units
    if units is None:
        flow = db.get(TwEtfFlow, (snap.code, snap.as_of))
        units = flow.units if flow else (info.units if info else None)
    aum = units * info.nav if units and info and info.nav else (info.aum if info else None)
    leveraged = snap.code[-1:] in ("L", "R") or "槓桿" in (info.category if info else "")
    issues = validate.check_holdings(
        snap.code,
        snap.as_of,
        [{"code": x.code, "kind": x.kind, "shares": x.shares} for x in snap.lines],
        prev_count,
        aum,
        stock_value,
        leveraged,
        today,
    )
    validate.record(db, issues)
    if validate.has_errors(issues):
        db.commit()
        logger.warning("ETF %s 持股驗證失敗，保留舊資料：%s", snap.code, [i.rule for i in issues])
        return False

    row = db.scalar(
        select(EtfHoldingSnapshot).where(
            EtfHoldingSnapshot.code == snap.code, EtfHoldingSnapshot.as_of == snap.as_of
        )
    )
    if row is None:
        row = EtfHoldingSnapshot(code=snap.code, as_of=snap.as_of)
        db.add(row)
    row.basis, row.source, row.total_units = snap.basis, snap.source, units
    row.fetched_at = datetime.now(UTC)
    row.lines = [
        EtfHoldingLine(
            code=x.code[:40], name=x.name[:200], kind=x.kind, shares=x.shares, amount=x.amount
        )
        for x in snap.lines
    ]
    db.commit()
    return True


def refresh_one(db: Session, code: str, today: date | None = None) -> bool:
    """抓取並寫入一檔 ETF 的最新持股。不支援的投信回傳 False；抓取失敗拋出例外。"""
    if get_settings().market_data_provider == "demo":
        return False
    today = today or datetime.now(UTC).date()
    issuer, name = _info_label(db.get(TwEtfInfo, code))
    adapter = adapter_for(code, issuer, name)
    if adapter is None:
        return False
    snap = adapter.fetch(code, today)
    if snap is None:
        return False
    return store(db, snap, today)


_attempts: dict[str, datetime] = {}  # 最近一次抓取失敗或沒有資料的時間（避免每次查詢都重抓）
RETRY_AFTER = timedelta(hours=1)


def ensure_fresh(db: Session, code: str, max_age_hours: float = 20) -> None:
    """查詢時順便確保持股是新的：投信支援、但沒有快照或快照太舊，就當場抓完整持股。

    不在觀察清單的 ETF 不會被爬蟲更新，比較時也能用完整持股。失敗只記錄（沿用舊資料或改用 Yahoo），
    一小時內不再重試。
    """
    if get_settings().market_data_provider == "demo":
        return
    now = datetime.now(UTC)
    if (last := _attempts.get(code)) and now - last < RETRY_AFTER:
        return
    fetched = db.scalar(
        select(func.max(EtfHoldingSnapshot.fetched_at)).where(EtfHoldingSnapshot.code == code)
    )
    if fetched is not None:
        fetched = fetched if fetched.tzinfo else fetched.replace(tzinfo=UTC)
        if now - fetched < timedelta(hours=max_age_hours):
            return
    if not supported(db, code)[0]:
        return
    try:
        stored = refresh_one(db, code)
    except Exception as exc:  # noqa: BLE001 - 投信網站暫時無法連線
        db.rollback()
        logger.warning("ETF %s 持股即時抓取失敗：%s", code, exc)
        stored = False
    if stored:
        _attempts.pop(code, None)
    else:
        _attempts[code] = now


def refresh(db: Session, codes: list[str], today: date | None = None) -> int:
    """逐檔更新；單檔失敗只記錄，不影響其他 ETF。回傳成功寫入的檔數。"""
    n, errors = 0, []
    for code in codes:
        try:
            n += refresh_one(db, code, today)
        except Exception as exc:  # noqa: BLE001 - 投信網站錯誤種類很多
            db.rollback()
            errors.append(f"{code}: {describe(exc)}")
            logger.warning("ETF %s 持股抓取失敗：%s", code, exc)
    if errors:
        validate.record(
            db,
            [
                validate.Issue("etf_holdings", "fetch_failed", validate.WARNING, e.split(":")[0], e)
                for e in errors
            ],
        )
        db.commit()
    if errors and n == 0:
        raise RuntimeError("; ".join(errors)[:2000])
    return n
