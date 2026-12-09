"""台股 ETF 持股張數的查詢與分析。

- 張數變化拆成兩部分：
  被動 = 前期股數 × (本期單位數 ÷ 前期單位數 − 1)，也就是申購買回帶來的增減；
  主動 = 總變化 − 被動，才是經理人實際的買賣。
- 權重由「股數 × 收盤價」換算（不抓投信的比例），分母是基金規模（單位數 × 淨值），
  所以現金、期貨部位不會被算進股票（例如槓桿 ETF 的台積電約 36%，而不是 100%）；
  用於重疊度、穿透分析。產業曝險則以股票部位為分母。
- 產業配置變化用「相同的最新收盤價」計算兩期權重，排除股價漲跌的影響。
"""

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.i18n import tk
from app.models import EtfHoldingLine, EtfHoldingSnapshot, TwEtfFlow, TwEtfInfo, TwSecurity
from app.services.sector import TW_INDUSTRY

LOT = 1000
TW_STOCK = re.compile(r"^(\d{4}|00\d{2,4}[A-Z]?)$")
FOREIGN = re.compile(r"^([A-Z][A-Z0-9.\-/]*) U[A-Z]$")  # 投信代碼 AAPL UQ → AAPL
UNIT = {"stock": "股", "future": "口", "bond": "面額"}  # 資料值：前端依此顯示單位
OTHER = tk("其他")


def is_tw_stock(code: str) -> bool:
    return bool(TW_STOCK.match(code))


def snapshots(db: Session, code: str, limit: int) -> list[EtfHoldingSnapshot]:
    return list(
        db.scalars(
            select(EtfHoldingSnapshot)
            .where(EtfHoldingSnapshot.code == code)
            .options(selectinload(EtfHoldingSnapshot.lines))
            .order_by(EtfHoldingSnapshot.as_of.desc())
            .limit(limit)
        )
    )


def _units(db: Session, snap: EtfHoldingSnapshot | None) -> float | None:
    if snap is None:
        return None
    if snap.total_units:
        return snap.total_units
    flow = db.get(TwEtfFlow, (snap.code, snap.as_of))
    return flow.units if flow else None


def symbol_of(code: str, sec: TwSecurity | None) -> str:
    """持股代碼 → 與 Yahoo 一致的代號（2330 → 2330.TW、3105 → 3105.TWO、AAPL UQ → AAPL）"""
    if is_tw_stock(code):
        return f"{code}.TWO" if sec and sec.market == "TPEx" else f"{code}.TW"
    m = FOREIGN.match(code)
    return m.group(1).replace("/", "-") if m else code


def _securities(db: Session, codes) -> dict[str, TwSecurity]:
    codes = [c for c in set(codes) if is_tw_stock(c)]
    if not codes:
        return {}
    return {s.code: s for s in db.scalars(select(TwSecurity).where(TwSecurity.code.in_(codes)))}


def view(db: Session, code: str, compare: int = 1) -> dict | None:
    """最新持股，並與往前第 compare 期比較。沒有快照回傳 None。"""
    snaps = snapshots(db, code, compare + 1)
    if not snaps:
        return None
    cur = snaps[0]
    base = snaps[min(compare, len(snaps) - 1)] if len(snaps) > 1 else None
    now = {x.code: x for x in cur.lines}
    prev = {x.code: x for x in base.lines} if base else {}
    u_now, u_base = _units(db, cur), _units(db, base)
    ratio = u_now / u_base if u_now and u_base else None
    secs = _securities(db, [*now, *prev])

    rows = []
    for c in [*now, *(k for k in prev if k not in now)]:
        line, old = now.get(c), prev.get(c)
        ref = line or old
        sec = secs.get(c)
        tw = ref.kind == "stock" and is_tw_stock(c)
        shares = line.shares if line else 0
        prev_shares = (old.shares if old else 0) if base else None
        close = sec.close if sec and tw else None
        value = shares * close if close else (line.amount if line else None)
        delta = shares - prev_shares if prev_shares is not None else None
        passive = active = None
        status = None
        if delta is not None:
            passive = prev_shares * (ratio - 1) if ratio and prev_shares else 0.0
            active = delta - passive
            noise = max(LOT if tw else 1, (prev_shares or 0) * 0.005)
            if old is None:
                status = "new"
            elif line is None:
                status = "removed"
            elif abs(active) <= noise:
                status = "unchanged"
            else:
                status = "increased" if active > 0 else "decreased"
        industry = TW_INDUSTRY.get(sec.industry_code) if sec else None
        rows.append(
            {
                "code": c,
                "symbol": symbol_of(c, sec),
                "name": ref.name or (sec.name if sec else ""),
                "kind": ref.kind,
                "unit": "張" if tw else UNIT.get(ref.kind, ""),
                "shares": shares,
                "lots": shares / LOT if tw else None,
                "prev_shares": prev_shares,
                "change": delta,
                "passive_change": passive,
                "active_change": active,
                "change_lots": delta / LOT if tw and delta is not None else None,
                "active_lots": active / LOT if tw and active is not None else None,
                "passive_lots": passive / LOT if tw and passive is not None else None,
                "close": close,
                "value": value,
                "weight": None,
                "status": status,
                "industry": (
                    industry[0] if industry else (tk("國外股票") if FOREIGN.match(c) else "")
                ),
                "_industry_code": sec.industry_code if sec else "",
                "_prev_value": (prev_shares or 0) * close if close else None,
            }
        )

    stock_rows = [r for r in rows if r["kind"] == "stock"]
    total = sum(r["value"] or 0 for r in stock_rows)
    info = db.get(TwEtfInfo, code)
    aum = u_now * info.nav if u_now and info and info.nav else None
    # 淨值與收盤價可能差一天：分母取兩者較大者，權重合計不會超過 100%
    denom = max(aum or 0, total)
    for r in stock_rows:
        r["weight"] = r["value"] / denom if denom and r["value"] else None
    rows.sort(key=lambda r: (r["kind"] != "stock", -(r["value"] or 0), -r["shares"]))
    industries = _industries(stock_rows, has_base=base is not None)
    for r in rows:
        r.pop("_industry_code"), r.pop("_prev_value")
    return {
        "code": code,
        "as_of": cur.as_of,
        "base_as_of": base.as_of if base else None,
        "basis": cur.basis,
        "source": cur.source,
        "total_units": u_now,
        "units_ratio": ratio,
        "stock_value": total or None,
        "aum": aum,
        "rows": rows,
        "industries": industries,
    }


def _industries(rows: list[dict], has_base: bool) -> list[dict]:
    now: dict[str, float] = {}
    old: dict[str, float] = {}
    meta: dict[str, tuple[str, str | None]] = {}
    for r in rows:
        if r["value"] is None and r["_prev_value"] is None:
            continue
        key = r["_industry_code"] or r["industry"] or OTHER
        entry = TW_INDUSTRY.get(r["_industry_code"])
        meta[key] = (entry[0], entry[2]) if entry else (r["industry"] or OTHER, None)
        now[key] = now.get(key, 0) + (r["value"] or 0)
        old[key] = old.get(key, 0) + (r["_prev_value"] or 0)
    tn, to = sum(now.values()), sum(old.values())
    out = []
    for key in sorted(now, key=lambda k: -now[k]):
        w = now[key] / tn if tn else 0
        pw = old[key] / to if has_base and to else None
        out.append(
            {
                "key": key,
                "label": meta[key][0],
                "index": meta[key][1],
                "weight": w,
                "prev_weight": pw,
                "change": w - pw if pw is not None else None,
            }
        )
    return out


def industry_exposure(db: Session, code: str) -> list[dict]:
    v = view(db, code, 1)
    return v["industries"] if v else []


def effective_holdings(db: Session, code: str) -> tuple[list[dict], object] | None:
    """以投信股數換算的完整持股（重疊度、穿透分析用）；沒有快照或無法換算市值時回傳 None"""
    v = view(db, code, 1)
    if not v:
        return None
    stocks = [r for r in v["rows"] if r["kind"] == "stock" and r["weight"]]
    if not stocks:
        return None
    return (
        [
            {
                "symbol": r["symbol"],
                "name": r["name"],
                "weight": round(r["weight"], 6),
                "shares": r["shares"],
                "lots": r["lots"],
            }
            for r in stocks
        ],
        v["as_of"],
    )


def holders_of(db: Session, stock: str) -> list[dict]:
    """最新持股中含有這檔股票的台股 ETF（股數、張數、以收盤價換算的權重）"""
    s = stock.strip().upper()
    head, _, suffix = s.partition(".")
    tw = suffix in ("TW", "TWO") or is_tw_stock(s)
    latest = (
        select(EtfHoldingSnapshot.code, func.max(EtfHoldingSnapshot.as_of).label("as_of"))
        .group_by(EtfHoldingSnapshot.code)
        .subquery()
    )
    q = (
        select(EtfHoldingSnapshot, EtfHoldingLine)
        .join(
            latest,
            (EtfHoldingSnapshot.code == latest.c.code)
            & (EtfHoldingSnapshot.as_of == latest.c.as_of),
        )
        .join(EtfHoldingLine, EtfHoldingLine.snapshot_id == EtfHoldingSnapshot.id)
        .where(EtfHoldingLine.kind == "stock")
    )
    if tw:
        q = q.where(EtfHoldingLine.code == head)
    else:
        q = q.where(EtfHoldingLine.code.like(f"{s} %"))
    out = []
    for snap, line in db.execute(q).all():
        v = view(db, snap.code, 1)
        row = next((r for r in v["rows"] if r["code"] == line.code), None) if v else None
        out.append(
            {
                "etf": snap.code,
                "as_of": snap.as_of,
                "shares": line.shares,
                "lots": line.shares / LOT if tw else None,
                "weight": row["weight"] if row else None,
                "active_lots": row["active_lots"] if row else None,
            }
        )
    return sorted(out, key=lambda r: -r["shares"])


def active_etf_codes(db: Session) -> list[str]:
    """主動式 ETF（代號以 A 結尾，例如 00981A）且投信支援持股張數"""
    from app.crawler import holdings as crawler_holdings

    codes = db.scalars(select(TwEtfInfo.code).where(TwEtfInfo.code.like("%A")))
    return sorted(c for c in codes if crawler_holdings.supported(db, c)[0])


def active_moves(db: Session, limit: int = 20) -> dict:
    """主動式 ETF 經理人動向：各檔最新一期相對前一期的「主動」加減碼（已扣除申贖造成的被動增減），
    跨 ETF 彙整成「幾檔同時加碼／減碼同一檔股票」的排行。
    """
    etfs, agg = [], {}
    snap_codes = db.scalars(
        select(EtfHoldingSnapshot.code)
        .where(EtfHoldingSnapshot.code.like("%A"))
        .group_by(EtfHoldingSnapshot.code)
    ).all()
    for code in sorted(snap_codes):
        v = view(db, code, 1)
        if v is None or v["base_as_of"] is None:
            continue
        info = db.get(TwEtfInfo, code)
        etfs.append(
            {
                "code": code,
                "name": info.name if info else code,
                "as_of": v["as_of"],
                "base_as_of": v["base_as_of"],
            }
        )
        for r in v["rows"]:
            if r["kind"] != "stock" or r["status"] not in (
                "new",
                "increased",
                "decreased",
                "removed",
            ):
                continue
            if r["active_lots"] is None or not is_tw_stock(r["code"]):
                continue
            a = agg.setdefault(
                r["code"],
                {
                    "code": r["code"],
                    "symbol": r["symbol"],
                    "name": r["name"],
                    "industry": r["industry"],
                    "buyers": [],
                    "sellers": [],
                    "net_lots": 0.0,
                    "net_amount": 0.0,
                },
            )
            amount = r["active_change"] * r["close"] if r["close"] else None
            entry = {
                "etf": code,
                "etf_name": etfs[-1]["name"],
                "lots": r["active_lots"],
                "amount": amount,
                "status": r["status"],
            }
            (a["buyers"] if r["active_lots"] > 0 else a["sellers"]).append(entry)
            a["net_lots"] += r["active_lots"]
            a["net_amount"] += amount or 0.0
    rows = list(agg.values())
    buys = sorted(
        (r for r in rows if r["buyers"]),
        key=lambda r: (-(len(r["buyers"]) - len(r["sellers"])), -r["net_amount"]),
    )
    sells = sorted(
        (r for r in rows if r["sellers"]),
        key=lambda r: (-(len(r["sellers"]) - len(r["buyers"])), r["net_amount"]),
    )
    return {"etfs": etfs, "buys": buys[:limit], "sells": sells[:limit]}
