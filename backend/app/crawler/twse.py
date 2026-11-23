"""台股 ETF 官方資料（臺灣證券交易所）。四個批次端點即可涵蓋所有上市與上櫃 ETF：

| 來源 | 內容 | 涵蓋 |
|---|---|---|
| TWSE OpenAPI t187ap47_L | 基金類型、追蹤指數、成立／上市日、經理人、是否含國外成分 | 上市 |
| ETF e添富 ajaxProductsResult | 發行投信、受益人數、規模 | 上市 |
| MIS all_etf.txt | 已發行單位數、淨值、預估淨值、市價、折溢價 | 上市＋上櫃 |
| ETF 分配收益 etfDiv | 除息日、發放日、每單位分配金額 | 上市 |

都是公開資料，使用可辨識的 User-Agent。TWSE / TPEx 沒有公布 ETF 成分股（見第 3 項）。
"""

import logging
import re
from datetime import UTC, date, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Asset, TwEtfInfo

logger = logging.getLogger(__name__)

URL_BASIC = "https://openapi.twse.com.tw/v1/opendata/t187ap47_L"
URL_PRODUCTS = "https://www.twse.com.tw/zh/ETFortune/ajaxProductsResult"
URL_NAV = "https://mis.twse.com.tw/stock/data/all_etf.txt"
URL_DIVIDENDS = "https://www.twse.com.tw/rwd/zh/ETF/etfDiv?response=json"

KEEP_DIVIDENDS = 12  # 每檔保留最近 12 次配息


# ---------------------------------------------------------------- 解析工具


def roc_date(text) -> date | None:
    """民國日期：'1151122'、'115年07月21日'、'115/07/21' → date；空值或格式不符回傳 None。"""
    if not text:
        return None
    digits = re.findall(r"\d+", str(text))
    try:
        if len(digits) == 1 and len(digits[0]) == 7:
            s = digits[0]
            y, m, d = int(s[:3]), int(s[3:5]), int(s[5:])
        elif len(digits) >= 3:
            y, m, d = (int(x) for x in digits[:3])
        else:
            return None
        return date(y + 1911, m, d)
    except ValueError:
        return None


def ad_date(text) -> date | None:
    """西元日期：'2003.06.30'、'20261123' → date"""
    digits = re.sub(r"\D", "", str(text or ""))
    if len(digits) != 8:
        return None
    try:
        return date(int(digits[:4]), int(digits[4:6]), int(digits[6:]))
    except ValueError:
        return None


def number(text) -> float | None:
    """'22,862'、'26.33'、26407000000、'-'、'' → float 或 None"""
    if text is None:
        return None
    if isinstance(text, int | float):
        return float(text)
    s = str(text).replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def short_name(text) -> str:
    """去掉名稱後的法定警語，例如「國泰20年美債(基金之配息來源可能為收益平準金)」"""
    return re.sub(r"[(（][^()（）]*(配息|收益平準金)[^()（）]*[)）]", "", str(text or "")).strip()


def subtype_from_category(category: str) -> str:
    """官方「基金類型」→ 子類型（代號字尾判斷不出來時使用）"""
    for key, label in (
        ("主動", "主動式"),
        ("債券", "債券"),
        ("期貨", "期貨/商品"),
        ("國外", "國外"),
        ("國內", "國內"),
    ):
        if key in category:
            return label
    return ""


# ---------------------------------------------------------------- 抓取


def _get_json(url: str):
    s = get_settings()
    resp = httpx.get(
        url,
        headers={"User-Agent": s.crawler_user_agent, "Accept": "application/json"},
        timeout=s.crawl_timeout_seconds * 2,  # 分配收益約 700 KB
        follow_redirects=True,
    )
    resp.raise_for_status()
    return resp.json()


def fetch_all() -> dict[str, dict]:
    """抓取四個來源並依 ETF 代號合併。MIS（淨值）是唯一涵蓋上櫃的來源，必須成功；其餘失敗只記錄。"""
    rows: dict[str, dict] = {}

    for g in _get_json(URL_NAV).get("a1", []):
        for r in g.get("msgArray", []) or []:
            code = str(r.get("a", "")).strip()
            if not code:
                continue
            units, nav = number(r.get("c")), number(r.get("h"))
            rows[code] = {
                "name": short_name(r.get("b")),
                "units": units,
                "price": number(r.get("e")),
                "nav_estimate": number(r.get("f")),
                "premium_pct": number(r.get("g")),
                "nav": nav,
                "quote_date": ad_date(r.get("i")),
                "aum": units * nav if units and nav else None,
            }

    listed: set[str] = set()
    try:
        for r in _get_json(URL_BASIC):
            code = str(r.get("基金代號", "")).strip()
            if not code:
                continue
            listed.add(code)
            foreign = r.get("是否包含國外成分股", "")
            rows.setdefault(code, {}).update(
                {
                    "name": short_name(r.get("基金簡稱")) or rows.get(code, {}).get("name", ""),
                    "category": r.get("基金類型", "") or "",
                    "index_name": _clean(r.get("標的指數/追蹤指數名稱")),
                    "manager": _clean(r.get("基金經理人")),
                    "inception_date": roc_date(r.get("成立日期")),
                    "listing_date": roc_date(r.get("上市日期")),
                    "has_foreign": {"是": True, "否": False}.get(foreign),
                }
            )
    except Exception as exc:  # noqa: BLE001 - 其餘來源是補充資料
        logger.warning("TWSE ETF 基本資料抓取失敗：%s", exc)

    try:
        for r in _get_json(URL_PRODUCTS).get("data", []):
            code = str(r.get("stockNo", "")).strip()
            if code not in rows:
                continue
            listed.add(code)
            row = rows[code]
            row["issuer"] = _clean(r.get("issuer")).replace("證券投資信託股份有限公司", "投信")
            row["holders"] = int(h) if (h := number(r.get("holders"))) is not None else None
            row["index_name"] = row.get("index_name") or _clean(r.get("indexName"))
            if not row.get("listing_date"):
                row["listing_date"] = ad_date(r.get("listingDate"))
            if not row.get("aum") and (av := number(r.get("totalAv"))):
                row["aum"] = av * 1e8  # 單位：億元
    except Exception as exc:  # noqa: BLE001
        logger.warning("ETF e添富資料抓取失敗：%s", exc)

    try:
        payload = _get_json(URL_DIVIDENDS)
        idx = {f: i for i, f in enumerate(payload.get("fields") or [])}
        amount_key = next((f for f in idx if f.startswith("收益分配金額")), None)

        def col(r, key):
            return r[idx[key]] if key in idx else None

        for r in payload.get("data", []):
            code = str(col(r, "證券代號") or "").strip()
            if code not in rows:
                continue
            rows[code].setdefault("dividends", []).append(
                {
                    "ex_date": _iso(roc_date(col(r, "除息交易日"))),
                    "pay_date": _iso(roc_date(col(r, "收益分配發放日"))),
                    "amount": number(col(r, amount_key)) if amount_key else None,
                }
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("ETF 分配收益抓取失敗：%s", exc)

    for code, row in rows.items():
        row["market"] = "TWSE" if code in listed else "TPEx"
        row["symbol"] = f"{code}.TW" if code in listed else f"{code}.TWO"
        divs = [d for d in row.get("dividends", []) if d.get("ex_date")]
        row["dividends"] = sorted(divs, key=lambda d: d["ex_date"], reverse=True)[:KEEP_DIVIDENDS]
    return rows


def _clean(v) -> str:
    s = str(v or "").strip()
    return "" if s in ("不適用", "-", "null", "None") else s


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


# ---------------------------------------------------------------- 寫入


def refresh(db: Session) -> int:
    """更新所有台股 ETF 官方資料，並以官方類型補足觀察清單商品的子類型。回傳更新筆數。"""
    if get_settings().market_data_provider == "demo":
        return 0
    rows = fetch_all()
    now = datetime.now(UTC)
    existing = {r.code: r for r in db.scalars(select(TwEtfInfo))}
    for code, data in rows.items():
        row = existing.get(code) or TwEtfInfo(code=code)
        for k, v in data.items():
            setattr(row, k, v)
        row.fetched_at = now
        db.add(row)

    # 官方資料一併修正目錄中的台股 ETF：類型、子類型、名稱
    for asset in db.scalars(select(Asset).where(Asset.symbol.like("00%"))):
        info = rows.get(asset.symbol.split(".")[0])
        if not info:
            continue
        asset.asset_type, asset.type_source = "etf", "auto"
        if not asset.asset_subtype:
            asset.asset_subtype = subtype_from_category(info.get("category", ""))
    db.commit()
    return len(rows)


def tw_symbol(symbol: str) -> bool:
    """是否可能是台股 ETF 代號（0050、00679B、0050.TW、00679B.TWO）"""
    return bool(re.match(r"^00\d{2,4}[A-Z]?(\.TWO?)?$", symbol.strip().upper()))


def get(db: Session, symbol: str) -> TwEtfInfo | None:
    """依代號（0050、0050.TW、00679B.TWO）取得官方資料"""
    code = symbol.strip().upper().split(".")[0]
    return db.get(TwEtfInfo, code)


def trailing_yield(info: TwEtfInfo, today: date | None = None) -> tuple[float | None, float | None]:
    """近 12 個月配息合計與殖利率（以最新市價計）"""
    today = today or date.today()
    total = 0.0
    for d in info.dividends or []:
        ex = date.fromisoformat(d["ex_date"])
        if (today - ex).days <= 365 and d.get("amount"):
            total += d["amount"]
    if not info.dividends:
        return None, None
    price = info.price or info.nav
    return total, (total / price if price else None)
