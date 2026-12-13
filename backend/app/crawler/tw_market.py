"""台股上市櫃證券（交易簡稱、收盤價、產業別）與 TWSE 產業類股指數。

| 來源 | 內容 |
|---|---|
| TWSE OpenAPI STOCK_DAY_ALL | 上市證券交易簡稱、收盤價（含 ETF） |
| TPEx OpenAPI tpex_mainboard_daily_close_quotes | 上櫃證券交易簡稱、收盤價（含 ETF） |
| TWSE OpenAPI t187ap03_L / TPEx mopsfin_t187ap03_O | 上市／上櫃公司產業別、全名 |
| TWSE OpenAPI MI_INDEX（當日）／ rwd MI_INDEX（指定日期） | 產業類股指數收盤 |

交易簡稱是 ETF 名稱的第一優先來源（例如 00980B「台新特選IG債10+」，而不是法定全名）；
收盤價用來把 ETF 持股張數換算成市值與權重；產業別用於產業評分與 ETF 產業曝險。
"""

import logging
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import http
from app.crawler.twse import clean_name, number, roc_date
from app.models import TwIndustryIndex, TwSecurity

logger = logging.getLogger(__name__)

URL_TWSE_QUOTES = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
URL_TPEX_QUOTES = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
URL_TWSE_COMPANIES = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
URL_TPEX_COMPANIES = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"
URL_INDEX_LATEST = "https://openapi.twse.com.tw/v1/exchangeReport/MI_INDEX"
URL_INDEX_HISTORY = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"

MARKET_INDEX = "發行量加權股價指數"
CLOSED = "__closed__"  # 標記休市日，回補時不再重複查詢
# 回補約 2 年（日曆天）：產業趨勢需要 63 個交易日，評分回測需要更長的歷史。
# 每輪爬蟲回補 25 天、每次查詢間隔 3 秒，約 10 小時補齊，不會對 TWSE 密集請求。
BACKFILL_DAYS = 730
_TAIPEI = ZoneInfo("Asia/Taipei")
HISTORY_INTERVAL = 3.0  # TWSE 網站對密集請求很敏感，指定日期查詢至少間隔 3 秒

# 股票為 4 碼、ETF 為 00 開頭；排除權證、ETN（02xxxx）、受益證券等
SECURITY_CODE = re.compile(r"^(\d{4}|00\d{2,4}[A-Z]?)$")


def _keep_index(name: str) -> bool:
    if name == MARKET_INDEX:
        return True
    return name.endswith("類指數") and not any(k in name for k in ("報酬", "槓桿", "反向"))


# ---------------------------------------------------------------- 證券


def fetch_securities() -> dict[str, dict]:
    """上市櫃證券。行情（簡稱、收盤價）必須成功；產業別失敗只記錄。"""
    rows: dict[str, dict] = {}
    for r in http.get_json(URL_TWSE_QUOTES):
        code = str(r.get("Code", "")).strip()
        if SECURITY_CODE.match(code):
            rows[code] = {
                "market": "TWSE",
                "name": clean_name(r.get("Name")),
                "close": number(r.get("ClosingPrice")),
                "quote_date": roc_date(r.get("Date")),
            }
    for r in http.get_json(URL_TPEX_QUOTES):
        code = str(r.get("SecuritiesCompanyCode", "")).strip()
        if SECURITY_CODE.match(code):
            rows[code] = {
                "market": "TPEx",
                "name": clean_name(r.get("CompanyName")),
                "close": number(r.get("Close")),
                "quote_date": roc_date(r.get("Date")),
            }
    for url, code_key, name_key, industry_key in (
        (URL_TWSE_COMPANIES, "公司代號", "公司名稱", "產業別"),
        (URL_TPEX_COMPANIES, "SecuritiesCompanyCode", "CompanyName", "SecuritiesIndustryCode"),
    ):
        try:
            for r in http.get_json(url):
                code = str(r.get(code_key, "")).strip()
                if code in rows:
                    rows[code]["industry_code"] = str(r.get(industry_key, "") or "").strip()
                    rows[code]["full_name"] = clean_name(r.get(name_key))
        except Exception as exc:  # noqa: BLE001 - 產業別是補充資料
            logger.warning("公司基本資料 %s 抓取失敗：%s", url, exc)
    return rows


def refresh_securities(db: Session) -> int:
    if get_settings().market_data_provider == "demo":
        return 0
    rows = fetch_securities()
    now = datetime.now(UTC)
    existing = {s.code: s for s in db.scalars(select(TwSecurity))}
    for code, data in rows.items():
        row = existing.get(code) or TwSecurity(code=code, full_name="", industry_code="")
        for k, v in data.items():
            if k in ("industry_code", "full_name") and not v:
                continue  # 產業別來源暫時失敗時保留舊值
            setattr(row, k, v)
        row.updated_at = now
        db.add(row)
    db.commit()
    return len(rows)


def securities(db: Session, codes) -> dict[str, TwSecurity]:
    codes = list(codes)
    if not codes:
        return {}
    return {s.code: s for s in db.scalars(select(TwSecurity).where(TwSecurity.code.in_(codes)))}


# ---------------------------------------------------------------- 產業類股指數


def _parse_latest(payload) -> tuple[date | None, dict[str, float]]:
    day, closes = None, {}
    for r in payload or []:
        name = str(r.get("指數", "")).strip()
        close = number(r.get("收盤指數"))
        if _keep_index(name) and close:
            closes[name] = close
            day = day or roc_date(r.get("日期"))
    return day, closes


def _parse_history(payload) -> dict[str, float]:
    if not payload or payload.get("stat") != "OK":
        return {}
    closes = {}
    for table in payload.get("tables") or []:
        fields = table.get("fields") or []
        if "指數" not in fields or "收盤指數" not in fields:
            continue
        i_name, i_close = fields.index("指數"), fields.index("收盤指數")
        for row in table.get("data") or []:
            name = str(row[i_name]).strip()
            close = number(row[i_close])
            if _keep_index(name) and close:
                closes.setdefault(name, close)
    return closes


def _store(db: Session, day: date, closes: dict[str, float]) -> None:
    existing = {
        r.name: r for r in db.scalars(select(TwIndustryIndex).where(TwIndustryIndex.date == day))
    }
    for name, close in closes.items():
        row = existing.get(name) or TwIndustryIndex(name=name, date=day)
        row.close = close
        db.add(row)


def refresh_industry_indices(db: Session, max_backfill: int = 10, today: date | None = None) -> int:
    """寫入最新一天的產業指數，並回補最多 max_backfill 個缺少的交易日。回傳寫入的天數。"""
    if get_settings().market_data_provider == "demo":
        return 0
    today = today or datetime.now(UTC).astimezone(_TAIPEI).date()
    day, closes = _parse_latest(http.get_json(URL_INDEX_LATEST))
    written = 0
    if day and closes:
        _store(db, day, closes)
        written += 1
    db.commit()

    for d in missing_days(db, today)[:max_backfill]:
        try:
            closes = _parse_history(
                http.get_json(
                    URL_INDEX_HISTORY,
                    interval=HISTORY_INTERVAL,
                    params={"date": d.strftime("%Y%m%d"), "type": "IND", "response": "json"},
                )
            )
        except Exception as exc:  # noqa: BLE001 - 回補失敗下次再試
            logger.warning("產業指數 %s 回補失敗：%s", d, exc)
            break
        _store(db, d, closes or {CLOSED: 0.0})
        db.commit()
        written += bool(closes)
    return written


def missing_days(db: Session, today: date | None = None) -> list[date]:
    """回補範圍內還沒查過的平日（新到舊；休市日查過後會留下 CLOSED 標記）"""
    today = today or datetime.now(UTC).astimezone(_TAIPEI).date()
    known = set(
        db.scalars(
            select(TwIndustryIndex.date)
            .where(TwIndustryIndex.date >= today - timedelta(days=BACKFILL_DAYS))
            .group_by(TwIndustryIndex.date)
        )
    )
    return [
        d
        for d in (today - timedelta(days=i) for i in range(1, BACKFILL_DAYS))
        if d.weekday() < 5 and d not in known
    ]


def index_series(db: Session, name: str, days: int = 90) -> list[tuple[date, float]]:
    rows = db.execute(
        select(TwIndustryIndex.date, TwIndustryIndex.close)
        .where(TwIndustryIndex.name == name)
        .order_by(TwIndustryIndex.date.desc())
        .limit(days)
    ).all()
    return [(d, c) for d, c in reversed(rows)]


def closed_days(db: Session, days: Iterable[date]) -> set[date]:
    """days 之中，證交所確認沒有開盤的日子（回補時留下的標記；範圍外或還沒查過的日期不算）"""
    return set(
        db.scalars(
            select(TwIndustryIndex.date).where(
                TwIndustryIndex.name == CLOSED, TwIndustryIndex.date.in_(list(days))
            )
        )
    )


def latest_index_date(db: Session) -> date | None:
    return db.scalar(select(func.max(TwIndustryIndex.date)).where(TwIndustryIndex.name != CLOSED))
