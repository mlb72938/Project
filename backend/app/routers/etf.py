from dataclasses import dataclass
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.crawler import etf as etf_svc
from app.crawler import holdings as holdings_crawler
from app.crawler import twse
from app.database import get_db
from app.errors import describe
from app.i18n import tk, tr
from app.models import EtfHoldingSnapshot, EtfProfile, Holding, TwEtfFlow, TwEtfInfo, User
from app.schemas import (
    ActiveMovesOut,
    EtfCompareIn,
    EtfCompareOut,
    EtfFlowPoint,
    EtfFlowRank,
    EtfFlowsOut,
    EtfHolderOut,
    EtfHoldingsOut,
    EtfProfileOut,
    LookthroughOut,
    TwEtfOut,
)
from app.security import get_current_user
from app.services import analytics, fx, prices
from app.services import holdings as holdings_svc
from app.services.market_data import MarketDataError

router = APIRouter(prefix="/api/etf", tags=["etf"])

TYPE_LABEL = {
    "stock": tk("股票"),
    "etf": "ETF",
    "crypto": tk("加密貨幣"),
    "fund": tk("基金"),
    "index": tk("指數"),
    "fx": tk("匯率"),
    "futures": tk("期貨"),
    "other": tk("其他"),
}
FUND_TYPES = ("etf", "fund")


def _known_non_fund(asset) -> bool:
    """目錄中已自動判定為非 ETF / 基金的商品（不必再向資料來源查成分股）"""
    return asset is not None and asset.type_source == "auto" and asset.asset_type not in FUND_TYPES


def _tw_out(db: Session, symbol: str) -> TwEtfOut | None:
    info = twse.get(db, symbol) if twse.tw_symbol(symbol) else None
    if info is None:
        return None
    out = TwEtfOut.model_validate(info)
    out.dividend_12m, out.dividend_yield = twse.trailing_yield(info)
    return out


@dataclass
class EtfView:
    """ETF 資料加上實際採用的持股：台股 ETF 有投信持股張數時用完整持股，否則用 Yahoo 前十大"""

    profile: EtfProfile
    holdings: list[dict]
    source: str = "yahoo"
    as_of: date | None = None

    @property
    def symbol(self) -> str:
        return self.profile.symbol

    @property
    def sector_weights(self) -> dict:
        return self.profile.sector_weights or {}


def _code(symbol: str) -> str | None:
    return symbol.split(".")[0] if twse.tw_symbol(symbol) else None


def _view(db: Session, p: EtfProfile) -> EtfView:
    code = _code(p.symbol)
    if code:  # 能從投信抓到完整持股的，就用完整持股（不在觀察清單也當場抓）
        holdings_crawler.ensure_fresh(db, code)
    eff = holdings_svc.effective_holdings(db, code) if code else None
    if eff:
        return EtfView(p, eff[0], "issuer", eff[1])
    return EtfView(p, p.holdings or [])


def _out(db: Session, v: EtfView) -> EtfProfileOut:
    p = v.profile
    tw = _tw_out(db, p.symbol)
    # 台股 ETF 以官方資料為準（Yahoo 的名稱是投信名稱、規模偶有錯誤）
    return EtfProfileOut(
        symbol=p.symbol,
        name=(tw.name if tw else "") or p.name,
        family=(tw.issuer if tw else "") or p.family or "",
        category=(tw.category if tw else "") or p.category or "",
        expense_ratio=p.expense_ratio,
        total_assets=(tw.aum if tw else None) or p.total_assets,
        turnover=p.turnover,
        holdings=v.holdings,
        sector_weights=p.sector_weights,
        asset_classes=p.asset_classes,
        data_source=p.data_source,
        fetched_at=p.fetched_at,
        **etf_svc.concentration(v),
        tw=tw,
        holdings_source=v.source,
        holdings_as_of=v.as_of,
    )


def _load(db: Session, symbol: str, refresh: bool = False) -> EtfProfile:
    asset = prices.find_asset(db, symbol)
    target = asset.symbol if asset else symbol
    info = twse.get(db, target) if twse.tw_symbol(target) else None
    if asset is None and info is not None:
        symbol = info.symbol  # 只輸入 00679B 也找得到 00679B.TWO
    elif _known_non_fund(asset):
        label = tr(TYPE_LABEL.get(asset.asset_type, asset.asset_type))
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr("{symbol} 是{label}，不是 ETF", symbol=asset.symbol, label=label),
        )
    try:
        p = etf_svc.get_profile(db, asset.symbol if asset else symbol.upper(), force=refresh)
    except Exception as exc:  # noqa: BLE001 - 資料來源錯誤種類很多，一律回報 502
        if info is not None:  # Yahoo 連不上，但有官方資料：照常顯示（不寫入快取）
            return EtfProfile(
                symbol=info.symbol,
                name=info.name,
                holdings=[],
                sector_weights={},
                asset_classes={},
                data_source="none",
                fetched_at=info.fetched_at,
            )
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            tr("ETF 資料來源暫時無法連線：{detail}", detail=describe(exc)),
        ) from exc
    # 有官方資料的台股 ETF 即使沒有成分股（例如債券 ETF）也可以查詢與比較
    if not etf_svc.is_etf(p) and info is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr("{symbol} 不是 ETF，或查無成分股資料", symbol=symbol.upper()),
        )
    return p


@router.get("/holders/{stock}", response_model=list[EtfHolderOut])
def holders(stock: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """哪些 ETF 持有這檔股票：台股 ETF 以投信持股張數為準，其他 ETF 比對 Yahoo 前十大。"""
    stock = stock.strip().upper()
    out: list[EtfHolderOut] = []
    with_shares = set()
    names = dict(db.execute(select(TwEtfInfo.code, TwEtfInfo.name)).all())
    for h in holdings_svc.holders_of(db, stock):
        info = db.get(TwEtfInfo, h["etf"])
        with_shares.add(h["etf"])
        out.append(
            EtfHolderOut(
                etf=info.symbol if info else h["etf"],
                name=names.get(h["etf"], ""),
                weight=h["weight"],
                shares=h["shares"],
                lots=h["lots"],
                active_lots=h["active_lots"],
                as_of=h["as_of"],
                source="issuer",
            )
        )
    for p in db.scalars(select(EtfProfile)):
        if _code(p.symbol) in with_shares:
            continue
        for h in p.holdings or []:
            if h["symbol"].upper() == stock:
                out.append(EtfHolderOut(etf=p.symbol, name=p.name, weight=h["weight"]))
    return sorted(out, key=lambda x: (-(x.shares or 0), -(x.weight or 0)))


@router.get("/active-moves", response_model=ActiveMovesOut)
def active_moves(
    limit: int = Query(20, ge=1, le=100),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """主動式 ETF 經理人動向：多檔主動式 ETF 同時加碼或減碼的股票（依最新一期持股變化）"""
    return ActiveMovesOut(**holdings_svc.active_moves(db, limit))


@router.get("/flows/top", response_model=list[EtfFlowRank])
def flows_top(
    side: Literal["create", "redeem"] = "create",
    by: Literal["lots", "amount"] = "lots",
    limit: int = Query(default=10, ge=1, le=50),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """最新一個交易日全市場的申購（create）或買回（redeem）排行"""
    day = db.scalar(select(func.max(TwEtfFlow.date)))
    if day is None:
        return []
    rows = []
    for f, info in db.execute(
        select(TwEtfFlow, TwEtfInfo)
        .join(TwEtfInfo, TwEtfInfo.code == TwEtfFlow.code)
        .where(TwEtfFlow.date == day, TwEtfFlow.units_change.is_not(None))
    ).all():
        ch = f.units_change or 0
        if (side == "create" and ch <= 0) or (side == "redeem" and ch >= 0):
            continue
        before = f.units - ch
        rows.append(
            EtfFlowRank(
                code=f.code,
                symbol=info.symbol,
                name=info.name,
                date=f.date,
                lots_change=ch / holdings_svc.LOT,
                amount=ch * f.nav if f.nav else None,
                units_lots=f.units / holdings_svc.LOT,
                change_pct=ch / before if before > 0 else None,
            )
        )
    key = (lambda r: abs(r.amount or 0)) if by == "amount" else (lambda r: abs(r.lots_change))
    return sorted(rows, key=key, reverse=True)[:limit]


def _tw_info_or_404(db: Session, symbol: str) -> TwEtfInfo:
    info = twse.get(db, symbol) if twse.tw_symbol(symbol) else None
    if info is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            tr("{symbol} 不是台股 ETF，或尚無官方資料", symbol=symbol.upper()),
        )
    return info


@router.get("/{symbol}/flows", response_model=EtfFlowsOut)
def flows(
    symbol: str,
    days: int = Query(default=60, ge=5, le=500),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """台股 ETF 每日申贖張數（歷史從開始記錄那天累積）"""
    info = _tw_info_or_404(db, symbol)
    points = [
        EtfFlowPoint(
            date=f.date,
            units=f.units,
            units_change=f.units_change,
            lots_change=f.units_change / holdings_svc.LOT if f.units_change is not None else None,
            amount=f.units_change * f.nav if f.units_change is not None and f.nav else None,
            nav=f.nav,
            price=f.price,
            premium_pct=f.premium_pct,
            gap=f.gap,
        )
        for f in twse.flows(db, info.code, days)
    ]

    def total(n):
        vals = [p.lots_change for p in points[-n:] if p.lots_change is not None]
        return sum(vals) if vals else None

    return EtfFlowsOut(
        code=info.code,
        name=info.name,
        points=points,
        lots_5d=total(5),
        lots_20d=total(20),
        units_lots=info.units / holdings_svc.LOT if info.units else None,
    )


@router.get("/{symbol}/holdings", response_model=EtfHoldingsOut)
def holdings(
    symbol: str,
    compare: int = Query(default=1, ge=1, le=60, description="與往前第幾期持股比較"),
    refresh: bool = False,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """台股 ETF 完整持股張數與變化（被動 = 申贖帶來的增減，主動 = 經理人買賣）"""
    info = _tw_info_or_404(db, symbol)
    ok, note = holdings_crawler.supported(db, info.code)
    has_any = db.scalar(
        select(EtfHoldingSnapshot.id).where(EtfHoldingSnapshot.code == info.code).limit(1)
    )
    if ok and (refresh or not has_any):
        try:
            holdings_crawler.refresh_one(db, info.code)
        except Exception as exc:  # noqa: BLE001 - 投信網站暫時無法連線：有舊資料就照常顯示
            db.rollback()
            if not has_any:
                raise HTTPException(
                    status.HTTP_502_BAD_GATEWAY,
                    tr("投信網站暫時無法連線：{detail}", detail=describe(exc)),
                ) from exc
    elif ok:
        holdings_crawler.ensure_fresh(db, info.code)  # 不在觀察清單的 ETF：快照太舊時更新
    v = holdings_svc.view(db, info.code, compare)
    if v is None:
        return EtfHoldingsOut(code=info.code, supported=ok, note=note or tk("投信尚未公布持股"))
    return EtfHoldingsOut(supported=ok, note=note, **v)


@router.get("/{symbol}", response_model=EtfProfileOut)
def profile(
    symbol: str,
    refresh: bool = False,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _out(db, _view(db, _load(db, symbol, refresh)))


@router.post("/compare", response_model=EtfCompareOut)
def compare(
    payload: EtfCompareIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    loaded = list({p.symbol: p for p in (_load(db, s) for s in payload.symbols)}.values())
    profiles = [_view(db, p) for p in loaded]
    symbols = [p.symbol for p in profiles]

    matrix = {
        a.symbol: {
            b.symbol: (
                round(sum(h["weight"] for h in a.holdings), 4)
                if a.symbol == b.symbol
                else etf_svc.overlap(a, b)
            )
            for b in profiles
        }
        for a in profiles
    }

    # 所有持股的聯集：有投信完整持股的 ETF 列出全部成分股與張數，其他 ETF 只有 Yahoo 前十大
    names, weights, lots = {}, {}, {}
    for p in profiles:
        for h in p.holdings:
            names.setdefault(h["symbol"], h["name"])
            weights.setdefault(h["symbol"], {})[p.symbol] = h["weight"]
            if h.get("lots") is not None:
                lots.setdefault(h["symbol"], {})[p.symbol] = h["lots"]
    holdings = sorted(
        (
            {
                "symbol": s,
                "name": names[s],
                "weights": w,
                "lots": lots.get(s, {}),
                "count": len(w),
            }
            for s, w in weights.items()
        ),
        key=lambda x: (-x["count"], -max(x["weights"].values())),
    )
    held = {p.symbol: {h["symbol"] for h in p.holdings} for p in profiles}
    common = {a: {b: len(held[a] & held[b]) for b in symbols} for a in symbols}
    sectors = sorted({k for p in profiles for k in p.sector_weights})
    sector_rows = [
        {
            "sector": k,
            "label": tr(etf_svc.SECTOR_LABEL.get(k, k)),
            **{p.symbol: p.sector_weights.get(k, 0) for p in profiles},
        }
        for k in sectors
    ]
    if any(_code(p.symbol) for p in profiles):  # 台股 ETF：依持股張數換算的官方產業別
        tw_sectors: dict[str, dict] = {}
        for p in profiles:
            code = _code(p.symbol)
            for row in holdings_svc.industry_exposure(db, code) if code else []:
                tw_sectors.setdefault(row["key"], {"sector": row["key"], "label": tr(row["label"])})
                tw_sectors[row["key"]][p.symbol] = row["weight"]
        if tw_sectors:
            sector_rows = [
                {**r, **{p.symbol: r.get(p.symbol, 0) for p in profiles}}
                for r in sorted(
                    tw_sectors.values(),
                    key=lambda r: -max(v for k, v in r.items() if k not in ("sector", "label")),
                )
            ]

    rf = get_settings().risk_free_rate
    closes, metrics = {}, {}
    for p in profiles:
        try:
            asset = prices.ensure_asset(db, p.symbol, asset_type="etf")
            close = prices.load_close(db, asset, payload.period)
            closes[p.symbol] = close
            metrics[p.symbol] = analytics.compute_metrics(close, rf)
        except MarketDataError:
            continue
    normalized, corr = analytics.compare(closes) if len(closes) >= 2 else ([], {})
    return EtfCompareOut(
        symbols=symbols,
        period=payload.period,
        profiles=[_out(db, p) for p in profiles],
        overlap=matrix,
        common=common,
        holdings=holdings,
        sectors=sector_rows,
        metrics=metrics,
        normalized=normalized,
        correlation=corr,
    )


lookthrough_router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


@lookthrough_router.get("/lookthrough", response_model=LookthroughOut)
def lookthrough(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """穿透分析：把持有的 ETF 拆成成分股，算出實際持有每檔股票的金額。"""
    holdings = db.scalars(
        select(Holding).where(Holding.user_id == user.id).options(selectinload(Holding.asset))
    ).all()
    exposure: dict[str, dict] = {}
    total, etf_value = 0.0, 0.0
    conv = fx.Converter(db, user.base_currency)

    others: set[str] = set()  # 「其他（ETF）」：ETF 未揭露或前十大以外的部分，不算重疊

    def add(sym, name, value, via):
        e = exposure.setdefault(sym, {"symbol": sym, "name": name, "value": 0.0, "via": {}})
        e["value"] += value
        e["via"][via] = e["via"].get(via, 0) + value

    for h in holdings:
        last = prices.last_change(db, h.asset)[0]
        rate = conv.rate(h.asset.currency)
        if last is None or rate is None:
            continue
        value = h.quantity * last * rate  # 以基準幣別計算
        total += value
        p = None if _known_non_fund(h.asset) else etf_svc.get_profile(db, h.asset.symbol)
        v = _view(db, p) if p is not None else None
        if v is not None and v.holdings:
            etf_value += value
            covered = 0.0
            for c in v.holdings:
                add(c["symbol"], c["name"], value * c["weight"], p.symbol)
                covered += c["weight"]
            if covered < 0.999:
                label = tr("未揭露部分") if v.source == "issuer" else tr("前十大以外成分股")
                other = tr("其他（{symbol}）", symbol=p.symbol)
                others.add(other)
                add(other, label, value * (1 - covered), p.symbol)
        else:
            add(h.asset.symbol, h.asset.name, value, "直接持有")
    rows = sorted(exposure.values(), key=lambda e: -e["value"])
    for r in rows:
        r["weight"] = r["value"] / total if total else 0
    overlaps = [r for r in rows if len(r["via"]) > 1 and r["symbol"] not in others]
    return LookthroughOut(
        base_currency=conv.base,
        total_value=total,
        etf_value=etf_value,
        exposures=rows,
        overlaps=[r["symbol"] for r in overlaps],
    )
