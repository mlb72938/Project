"""台股除權息預告：上市 TWSE OpenAPI TWT48U_ALL、上櫃 TPEx OpenAPI tpex_exright_prepost。

兩者都包含 ETF 的收益分配（除息）。現金股利在董事會或投信公告前可能是空值，之後的爬蟲會補上。
"""

import logging
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import http
from app.crawler.tw_market import _TAIPEI
from app.crawler.twse import clean_name, number, roc_date
from app.errors import describe
from app.models import TwDividendEvent

logger = logging.getLogger(__name__)

URL_TWSE = "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL"
URL_TPEX = "https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost"
RETENTION_DAYS = 400


def _kind(text: str) -> str:
    t = (text or "").replace("除", "").strip()
    return {"息": "息", "權": "權", "權息": "權息"}.get(t, t[:4] or "息")


def _positive(x) -> float | None:
    v = number(x)
    return v if v else None  # 0 或空值 = 未公告 / 無


def parse_twse(items: list[dict]) -> list[dict]:
    out = []
    for r in items or []:
        d = roc_date(r.get("Date"))
        code = str(r.get("Code", "")).strip()
        if d and code:
            out.append(
                {
                    "code": code,
                    "ex_date": d,
                    "kind": _kind(r.get("Exdividend", "")),
                    "name": clean_name(r.get("Name")),
                    "market": "TWSE",
                    "cash_dividend": _positive(r.get("CashDividend")),
                    "stock_dividend": _positive(r.get("StockDividendRatio")),
                }
            )
    return out


def parse_tpex(items: list[dict]) -> list[dict]:
    out = []
    for r in items or []:
        d = roc_date(r.get("ExRrightsExDividendDate"))
        code = str(r.get("SecuritiesCompanyCode", "")).strip()
        if d and code:
            out.append(
                {
                    "code": code,
                    "ex_date": d,
                    "kind": _kind(r.get("ExRrightsExDividend", "")),
                    "name": clean_name(r.get("CompanyName")),
                    "market": "TPEx",
                    "cash_dividend": _positive(r.get("CashDividend")),
                    "stock_dividend": _positive(r.get("StockDividendRatio")),
                }
            )
    return out


def store(db: Session, rows: list[dict]) -> int:
    seen: dict[tuple, TwDividendEvent] = {}  # 同一批可能重複列出同一事件
    for r in rows:
        key = (r["code"], r["ex_date"], r["kind"])
        ev = seen.get(key) or db.get(TwDividendEvent, key)
        if ev is None:
            ev = TwDividendEvent(code=r["code"], ex_date=r["ex_date"], kind=r["kind"])
            db.add(ev)
        seen[key] = ev
        ev.name, ev.market = r["name"] or ev.name, r["market"]
        # 已公告的金額不被之後的空值蓋掉（預告表在除息後可能不再列出金額）
        if r["cash_dividend"] is not None:
            ev.cash_dividend = r["cash_dividend"]
        if r["stock_dividend"] is not None:
            ev.stock_dividend = r["stock_dividend"]
    db.flush()
    return len(rows)


def refresh(db: Session, today: date | None = None) -> int:
    if get_settings().market_data_provider == "demo":
        return 0
    today = today or datetime.now(UTC).astimezone(_TAIPEI).date()
    written = 0
    errors = []
    for url, parse in ((URL_TWSE, parse_twse), (URL_TPEX, parse_tpex)):
        try:
            written += store(db, parse(http.get_json(url)))
        except Exception as exc:  # noqa: BLE001 - 另一個市場照常更新
            db.rollback()
            errors.append(f"{urlsplit(url).hostname}：{describe(exc)}")
    db.execute(
        delete(TwDividendEvent).where(
            TwDividendEvent.ex_date < today - timedelta(days=RETENTION_DAYS)
        )
    )
    db.commit()
    if errors and not written:
        raise RuntimeError("；".join(errors))
    for e in errors:
        logger.warning("除權息預告抓取失敗：%s", e)
    return written


def events(db: Session, codes: list[str] | None, start: date, end: date) -> list[TwDividendEvent]:
    q = select(TwDividendEvent).where(
        TwDividendEvent.ex_date >= start, TwDividendEvent.ex_date <= end
    )
    if codes is not None:
        q = q.where(TwDividendEvent.code.in_(codes))
    return list(db.scalars(q.order_by(TwDividendEvent.ex_date, TwDividendEvent.code)))
