"""台股籌碼：三大法人買賣超與融資融券餘額。

| 來源 | 內容 | 日期 |
|---|---|---|
| TWSE rwd fund/T86 | 上市三大法人買賣超（股） | 可指定日期，能回補 |
| TWSE rwd marginTrading/MI_MARGN | 上市融資融券餘額（張） | 可指定日期，能回補 |
| TPEx OpenAPI tpex_3insti_daily_trading | 上櫃三大法人買賣超（股） | 只有最新一天 |
| TPEx OpenAPI tpex_mainboard_margin_balance | 上櫃融資融券餘額（張） | 只有最新一天 |

法人約 16:30 公布、資券較晚（約 21:00），同一天的資料可能分兩輪補齊。
上市部分依交易日曆（產業指數的日期）回補最近約 3 個月，每輪最多查詢 MAX_QUERIES 次、間隔 3 秒。
"""

import logging
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import http, validate
from app.crawler.tw_market import _TAIPEI, CLOSED, HISTORY_INTERVAL, SECURITY_CODE
from app.crawler.twse import number, roc_date
from app.i18n import tk
from app.models import TwChip, TwIndustryIndex

logger = logging.getLogger(__name__)

URL_T86 = "https://www.twse.com.tw/rwd/zh/fund/T86"
URL_MARGIN = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN"
URL_TPEX_INST = "https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading"
URL_TPEX_MARGIN = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance"

BACKFILL_TRADING_DAYS = 60
MAX_QUERIES = 8
RETENTION_DAYS = 400
MIN_TWSE_ROWS = 500  # 上市法人買賣超正常約 1,300 檔；太少代表格式改變或資料不完整

INST = ("foreign_net", "trust_net", "dealer_net", "total_net")
MARGIN = ("margin_balance", "margin_change", "short_balance", "short_change")


def _int(x) -> int | None:
    v = number(x)
    return None if v is None else int(round(v))


def _sum(*xs) -> int | None:
    vals = [_int(x) for x in xs]
    return None if any(v is None for v in vals) else sum(vals)  # type: ignore[arg-type]


def _change(prev, today) -> tuple[int | None, int | None]:
    """（今日餘額, 增減）；TWSE OpenAPI 以空字串表示 0"""
    t, p = _int(today if today != "" else 0), _int(prev if prev != "" else 0)
    return t, (t - p if t is not None and p is not None else None)


# ---------------------------------------------------------------- 解析


def parse_t86(payload: dict) -> tuple[date | None, dict[str, dict]]:
    if not payload or payload.get("stat") != "OK":
        return None, {}
    fields = payload.get("fields") or []
    idx = {f: i for i, f in enumerate(fields)}
    need = (
        "證券代號",
        "外陸資買賣超股數(不含外資自營商)",
        "外資自營商買賣超股數",
        "投信買賣超股數",
        "自營商買賣超股數",
        "三大法人買賣超股數",
    )
    if any(k not in idx for k in need):
        raise ValueError(f"T86 欄位改變：{fields}")
    rows = {}
    for r in payload.get("data") or []:
        code = str(r[idx["證券代號"]]).strip()
        if not SECURITY_CODE.match(code):
            continue
        rows[code] = {
            "foreign_net": _sum(
                r[idx["外陸資買賣超股數(不含外資自營商)"]], r[idx["外資自營商買賣超股數"]]
            ),
            "trust_net": _int(r[idx["投信買賣超股數"]]),
            "dealer_net": _int(r[idx["自營商買賣超股數"]]),
            "total_net": _int(r[idx["三大法人買賣超股數"]]),
        }
    return _ymd(payload.get("date")), rows


def parse_twse_margin(payload: dict) -> tuple[date | None, dict[str, dict]]:
    """融資融券彙總表：欄位名稱重複（融資、融券各一組），依位置取值"""
    if not payload or payload.get("stat") != "OK":
        return None, {}
    rows = {}
    for table in payload.get("tables") or []:
        fields = table.get("fields") or []
        if not fields or fields[0] != "代號" or len(fields) < 13:
            continue
        for r in table.get("data") or []:
            code = str(r[0]).strip()
            if not SECURITY_CODE.match(code):
                continue
            mb, mc = _change(r[5], r[6])
            sb, sc = _change(r[10], r[11])
            rows[code] = {
                "margin_balance": mb,
                "margin_change": mc,
                "short_balance": sb,
                "short_change": sc,
            }
    return _ymd(payload.get("date")), rows


def parse_tpex_inst(items: list[dict]) -> tuple[date | None, dict[str, dict]]:
    day, rows = None, {}
    for r in items or []:
        code = str(r.get("SecuritiesCompanyCode", "")).strip()
        if not SECURITY_CODE.match(code):
            continue
        day = day or roc_date(r.get("Date"))
        rows[code] = {
            "foreign_net": _int(r.get("ForeignInvestorsInclude MainlandAreaInvestors-Difference")),
            "trust_net": _int(r.get("SecuritiesInvestmentTrustCompanies-Difference")),
            "dealer_net": _int(r.get("Dealers-Difference")),
            "total_net": _int(r.get("TotalDifference")),
        }
    return day, rows


def parse_tpex_margin(items: list[dict]) -> tuple[date | None, dict[str, dict]]:
    day, rows = None, {}
    for r in items or []:
        code = str(r.get("SecuritiesCompanyCode", "")).strip()
        if not SECURITY_CODE.match(code):
            continue
        day = day or roc_date(r.get("Date"))
        mb, mc = _change(r.get("MarginPurchaseBalancePreviousDay"), r.get("MarginPurchaseBalance"))
        sb, sc = _change(r.get("ShortSaleBalancePreviousDay"), r.get("ShortSaleBalance"))
        rows[code] = {
            "margin_balance": mb,
            "margin_change": mc,
            "short_balance": sb,
            "short_change": sc,
        }
    return day, rows


def _ymd(text) -> date | None:
    s = str(text or "")
    if len(s) != 8 or not s.isdigit():
        return None
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


# ---------------------------------------------------------------- 寫入


def store(db: Session, day: date, market: str, rows: dict[str, dict]) -> int:
    """合併寫入（法人與資券分開到達，只更新有值的欄位）"""
    existing = {
        c.code: c
        for c in db.scalars(select(TwChip).where(TwChip.date == day, TwChip.code.in_(rows)))
    }
    for code, values in rows.items():
        row = existing.get(code) or TwChip(code=code, date=day, market=market)
        for k, v in values.items():
            setattr(row, k, v)
        db.add(row)
    db.flush()  # Session 沒有 autoflush：同一交易內再次合併（資券接在法人之後）時才查得到
    return len(rows)


def trading_days(db: Session, today: date, n: int) -> list[date]:
    """最近 n 個交易日（新到舊）：以產業指數的日期為交易日曆，今天是平日也列入"""
    days = list(
        db.scalars(
            select(TwIndustryIndex.date)
            .where(TwIndustryIndex.name != CLOSED, TwIndustryIndex.date < today)
            .group_by(TwIndustryIndex.date)
            .order_by(TwIndustryIndex.date.desc())
            .limit(n)
        )
    )
    return ([today] if today.weekday() < 5 else []) + days


def _status(db: Session, days: Iterable[date]) -> dict[date, tuple[bool, bool]]:
    """各交易日上市資料是否已有（法人, 資券）"""
    out: dict[date, tuple[bool, bool]] = {}
    for d in days:
        inst = db.scalar(
            select(TwChip.code)
            .where(TwChip.date == d, TwChip.market == "TWSE", TwChip.total_net.is_not(None))
            .limit(1)
        )
        margin = db.scalar(
            select(TwChip.code)
            .where(TwChip.date == d, TwChip.market == "TWSE", TwChip.margin_balance.is_not(None))
            .limit(1)
        )
        out[d] = (inst is not None, margin is not None)
    return out


def pending(db: Session, today: date | None = None) -> bool:
    """回補範圍內還有缺資料的交易日（今天除外：今天的資料由收盤後的排程補上）"""
    if get_settings().market_data_provider == "demo":
        return False
    today = today or datetime.now(UTC).astimezone(_TAIPEI).date()
    days = [d for d in trading_days(db, today, BACKFILL_TRADING_DAYS) if d != today]
    return any(not (a and b) for a, b in _status(db, days).values())


def _twse_day(db: Session, d: date, need_inst: bool, need_margin: bool) -> tuple[int, int]:
    """查詢上市某一天；回傳（查詢次數, 寫入筆數）"""
    queries = written = 0
    params = {"date": d.strftime("%Y%m%d"), "response": "json"}
    if need_inst:
        queries += 1
        day, rows = parse_t86(
            http.get_json(
                URL_T86, interval=HISTORY_INTERVAL, params=params | {"selectType": "ALLBUT0999"}
            )
        )
        if day == d and rows:
            if len(rows) < MIN_TWSE_ROWS:
                issue = validate.Issue(
                    "tw_chips",
                    "rows_low",
                    validate.ERROR,
                    d.isoformat(),
                    tk("上市法人買賣超只有 {n} 檔（正常約 1,300 檔），未寫入").format(n=len(rows)),
                )
                validate.record(db, [issue])
            else:
                written += store(db, d, "TWSE", rows)
    if need_margin:
        queries += 1
        day, rows = parse_twse_margin(
            http.get_json(
                URL_MARGIN, interval=HISTORY_INTERVAL, params=params | {"selectType": "ALL"}
            )
        )
        if day == d and rows:
            written += store(db, d, "TWSE", rows)
    db.commit()
    return queries, written


def refresh(db: Session, today: date | None = None) -> int:
    """更新上櫃最新一天，並補齊上市最近的交易日。回傳寫入筆數。"""
    if get_settings().market_data_provider == "demo":
        return 0
    today = today or datetime.now(UTC).astimezone(_TAIPEI).date()
    written = 0
    for url, parse in ((URL_TPEX_INST, parse_tpex_inst), (URL_TPEX_MARGIN, parse_tpex_margin)):
        try:
            day, rows = parse(http.get_json(url))
        except Exception as exc:  # noqa: BLE001 - 上櫃失敗不影響上市
            logger.warning("上櫃籌碼 %s 抓取失敗：%s", url, exc)
            continue
        if day and rows:
            written += store(db, day, "TPEx", rows)
    db.commit()

    queries = 0
    days = trading_days(db, today, BACKFILL_TRADING_DAYS)
    for d, (has_inst, has_margin) in _status(db, days).items():
        if has_inst and has_margin:
            continue
        if queries >= MAX_QUERIES:
            break
        try:
            q, n = _twse_day(db, d, not has_inst, not has_margin)
        except Exception as exc:  # noqa: BLE001 - 下一輪再補
            db.rollback()
            logger.warning("上市籌碼 %s 抓取失敗：%s", d, exc)
            break
        queries += q
        written += n

    cutoff = today - timedelta(days=RETENTION_DAYS)
    db.execute(delete(TwChip).where(TwChip.date < cutoff))
    db.commit()
    return written


def series(db: Session, code: str, days: int = 60) -> list[TwChip]:
    """某檔證券最近 days 個有資料的交易日（舊到新）"""
    rows = db.scalars(
        select(TwChip).where(TwChip.code == code).order_by(TwChip.date.desc()).limit(days)
    ).all()
    return list(reversed(rows))


def latest_date(db: Session, field: str = "total_net") -> date | None:
    col = getattr(TwChip, field)
    return db.scalar(
        select(TwChip.date).where(col.is_not(None)).order_by(TwChip.date.desc()).limit(1)
    )
