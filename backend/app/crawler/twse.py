"""台股 ETF 官方資料（臺灣證券交易所）。四個批次端點即可涵蓋所有上市與上櫃 ETF：

| 來源 | 內容 | 涵蓋 |
|---|---|---|
| TWSE OpenAPI t187ap47_L | 基金類型、追蹤指數、成立／上市日、經理人、是否含國外成分 | 上市 |
| ETF e添富 ajaxProductsResult | 發行投信、受益人數、規模 | 上市 |
| MIS all_etf.txt | 已發行單位數與當日增減（申贖）、淨值、預估淨值、市價、折溢價 | 上市＋上櫃 |
| ETF 分配收益 etfDiv | 除息日、發放日、每單位分配金額 | 上市 |

都是公開資料，使用可辨識的 User-Agent。TWSE / TPEx 沒有公布 ETF 成分股，持股張數由
app/crawler/holdings 向各投信抓取。

名稱以交易所的交易簡稱為準（tw_securities，見 tw_market.py），其次才是上述來源的簡稱；
法定全名另存 full_name。MIS 只提供當天的單位數增減，每日申贖歷史累積在 tw_etf_flows。
"""

import html
import logging
import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Asset, EtfProfile, TwEtfFlow, TwEtfInfo, TwSecurity

logger = logging.getLogger(__name__)
_TAIPEI = ZoneInfo("Asia/Taipei")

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


_RENAME_NOTE = re.compile(r"[(（]\s*原名(稱)?\s*[：:].*$")
_DIVIDEND_NOTE = re.compile(r"[(（][^()（）]*(配息|收益平準金)[^()（）]*[)）]")


def clean_name(text) -> str:
    """清理名稱：還原 HTML 跳脫字元（S&amp;P → S&P）、去掉更名註記「(原名：…)」與配息警語
    「(基金之配息來源可能為收益平準金…)」。更名註記一定在最後，且內容可能含有括號，直接截到結尾。"""
    s = html.unescape(str(text or "")).replace("\u3000", " ")
    s = _RENAME_NOTE.sub("", s)
    s = _DIVIDEND_NOTE.sub("", s)
    return re.sub(r"\s+", " ", s).strip()


short_name = clean_name  # 舊名稱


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
            name = clean_name(r.get("b"))
            rows[code] = {
                "name": name,
                # 部分投信在 MIS 填的是法定全名（「…證券投資信託基金」），先記下，有官方全名時再覆蓋
                "full_name": name if "基金" in name else "",
                "units": units,
                "units_change": number(r.get("d")),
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
                    "name": clean_name(r.get("基金簡稱")) or rows.get(code, {}).get("name", ""),
                    "full_name": clean_name(r.get("基金中文名稱"))
                    or rows.get(code, {}).get("full_name", ""),
                    "category": r.get("基金類型", "") or "",
                    "index_name": clean_name(_clean(r.get("標的指數/追蹤指數名稱"))),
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
            row["index_name"] = row.get("index_name") or clean_name(_clean(r.get("indexName")))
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


def _weekdays_between(a: date, b: date) -> int:
    """a、b 之間（不含兩端）的平日天數；用來判斷申贖紀錄是否漏抓（遇到國定假日會誤判為漏抓）"""
    return sum(1 for i in range(1, (b - a).days) if (a + timedelta(days=i)).weekday() < 5)


CLOSE_UPDATE = time(17, 30)  # 台北時間；收盤後的資料最早這時候更新（與 jobs.AFTER_CLOSE 相同）


def _not_updated_yet(data: dict, prev: TwEtfFlow, now: datetime) -> bool:
    """盤中：MIS 的日期已經是今天，但單位數與增減都還是前一個交易日的內容"""
    local = now.astimezone(_TAIPEI)
    return (
        data.get("quote_date") == local.date()
        and local.time() < CLOSE_UPDATE
        and bool(data.get("units_change"))
        and (data.get("units"), data["units_change"]) == (prev.units, prev.units_change)
    )


def refresh(db: Session, today: date | None = None, now: datetime | None = None) -> int:
    """更新所有台股 ETF 官方資料與當日申贖，並修正目錄中台股 ETF 的類型、子類型與名稱。

    回傳更新筆數。"""
    from app.crawler import validate

    if get_settings().market_data_provider == "demo":
        return 0
    rows = fetch_all()
    now = now or datetime.now(UTC)
    today = today or now.date()
    # 交易簡稱優先：上櫃 ETF 不在 t187ap47_L，MIS 又常給法定全名
    trading = dict(
        db.execute(
            select(TwSecurity.code, TwSecurity.name).where(TwSecurity.code.in_(list(rows)))
        ).all()
    )
    existing = {r.code: r for r in db.scalars(select(TwEtfInfo))}
    recent: dict[str, dict[date, TwEtfFlow]] = {}
    for f in db.scalars(select(TwEtfFlow).where(TwEtfFlow.date >= today - timedelta(days=30))):
        recent.setdefault(f.code, {})[f.date] = f

    issues = []
    for code, data in rows.items():
        if trading.get(code):
            data["name"] = trading[code]
        qd = data.get("quote_date")
        flows = recent.get(code, {})
        earlier = [flows[d] for d in sorted(flows) if qd and d < qd]
        prev = earlier[-1] if earlier else None
        gap = bool(prev and _weekdays_between(prev.date, qd) > 0)
        prev_diff = None
        if len(earlier) > 1 and not earlier[-1].gap:
            prev_diff = earlier[-1].units - earlier[-2].units
        if pending := prev is not None and _not_updated_yet(data, prev, now):
            data["units_change"] = None  # 不把前一天的申贖當成今天的；收盤後會再更新
        row_issues = validate.check_tw_etf(
            code, data, prev.units if prev else None, gap, today, prev_diff
        )
        issues += row_issues

        row = existing.get(code) or TwEtfInfo(code=code)
        for k, v in data.items():
            setattr(row, k, v)
        row.fetched_at = now
        db.add(row)
        if qd and data.get("units") and not pending and not validate.has_errors(row_issues):
            change, source = data.get("units_change"), "mis"
            if change is None and prev is not None and not gap:
                change, source = data["units"] - prev.units, "diff"
            flow = flows.get(qd) or TwEtfFlow(code=code, date=qd)
            flow.units, flow.units_change = data["units"], change
            flow.nav, flow.price, flow.premium_pct = (
                data.get("nav"),
                data.get("price"),
                data.get("premium_pct"),
            )
            flow.source, flow.gap, flow.fetched_at = source, gap, now
            db.add(flow)

    # 官方資料一併修正目錄中的台股 ETF：類型、子類型、名稱（Yahoo 給的是投信英文名稱）
    for asset in db.scalars(select(Asset).where(Asset.symbol.like("00%"))):
        info = rows.get(asset.symbol.split(".")[0])
        if not info:
            continue
        asset.asset_type, asset.type_source = "etf", "auto"
        if not asset.asset_subtype:
            asset.asset_subtype = subtype_from_category(info.get("category", ""))
        if info.get("name"):
            asset.name = info["name"]
    for profile in db.scalars(select(EtfProfile).where(EtfProfile.symbol.like("00%"))):
        info = rows.get(profile.symbol.split(".")[0])
        if info and info.get("name"):
            profile.name = info["name"]
    validate.record(db, issues)
    db.commit()
    return len(rows)


def official_name(db: Session, symbol: str) -> str:
    """台股 ETF 的官方名稱（目錄新增商品時使用，不必等下一輪爬蟲）"""
    info = get(db, symbol) if tw_symbol(symbol) else None
    return info.name if info else ""


def flows(db: Session, code: str, days: int = 60) -> list[TwEtfFlow]:
    rows = db.scalars(
        select(TwEtfFlow).where(TwEtfFlow.code == code).order_by(TwEtfFlow.date.desc()).limit(days)
    ).all()
    return list(reversed(rows))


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
