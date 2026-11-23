from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.crawler import etf as etf_svc
from app.crawler import twse
from app.database import get_db
from app.models import EtfProfile, Holding, User
from app.schemas import EtfCompareIn, EtfCompareOut, EtfProfileOut, LookthroughOut, TwEtfOut
from app.security import get_current_user
from app.services import analytics, prices
from app.services.market_data import MarketDataError

router = APIRouter(prefix="/api/etf", tags=["etf"])

TYPE_LABEL = {
    "stock": "股票",
    "etf": "ETF",
    "crypto": "加密貨幣",
    "fund": "基金",
    "index": "指數",
    "fx": "匯率",
    "futures": "期貨",
    "other": "其他",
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


def _out(db: Session, p: EtfProfile) -> EtfProfileOut:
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
        holdings=p.holdings,
        sector_weights=p.sector_weights,
        asset_classes=p.asset_classes,
        data_source=p.data_source,
        fetched_at=p.fetched_at,
        **etf_svc.concentration(p),
        tw=tw,
    )


def _load(db: Session, symbol: str, refresh: bool = False) -> EtfProfile:
    asset = prices.find_asset(db, symbol)
    target = asset.symbol if asset else symbol
    info = twse.get(db, target) if twse.tw_symbol(target) else None
    if asset is None and info is not None:
        symbol = info.symbol  # 只輸入 00679B 也找得到 00679B.TWO
    elif _known_non_fund(asset):
        label = TYPE_LABEL.get(asset.asset_type, asset.asset_type)
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{asset.symbol} 是{label}，不是 ETF")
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
            status.HTTP_502_BAD_GATEWAY, f"ETF 資料來源暫時無法連線：{exc}"
        ) from exc
    # 有官方資料的台股 ETF 即使沒有成分股（例如債券 ETF）也可以查詢與比較
    if not etf_svc.is_etf(p) and info is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"{symbol.upper()} 不是 ETF，或查無成分股資料"
        )
    return p


@router.get("/holders/{stock}")
def holders(stock: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """已快取的 ETF 中，哪些持有這檔股票（依權重排序）。"""
    stock = stock.strip().upper()
    out = []
    for p in db.scalars(select(EtfProfile)):
        for h in p.holdings or []:
            if h["symbol"].upper() == stock:
                out.append({"etf": p.symbol, "name": p.name, "weight": h["weight"]})
    return sorted(out, key=lambda x: -x["weight"])


@router.get("/{symbol}", response_model=EtfProfileOut)
def profile(
    symbol: str,
    refresh: bool = False,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _out(db, _load(db, symbol, refresh))


@router.post("/compare", response_model=EtfCompareOut)
def compare(
    payload: EtfCompareIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    profiles = list({p.symbol: p for p in (_load(db, s) for s in payload.symbols)}.values())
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

    # 所有前十大持股的聯集
    names, weights = {}, {}
    for p in profiles:
        for h in p.holdings:
            names.setdefault(h["symbol"], h["name"])
            weights.setdefault(h["symbol"], {})[p.symbol] = h["weight"]
    holdings = sorted(
        (
            {"symbol": s, "name": names[s], "weights": w, "count": len(w)}
            for s, w in weights.items()
        ),
        key=lambda x: (-x["count"], -max(x["weights"].values())),
    )
    sectors = sorted({k for p in profiles for k in p.sector_weights})
    sector_rows = [
        {
            "sector": k,
            "label": etf_svc.SECTOR_LABEL.get(k, k),
            **{p.symbol: p.sector_weights.get(k, 0) for p in profiles},
        }
        for k in sectors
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

    def add(sym, name, value, via):
        e = exposure.setdefault(sym, {"symbol": sym, "name": name, "value": 0.0, "via": {}})
        e["value"] += value
        e["via"][via] = e["via"].get(via, 0) + value

    for h in holdings:
        last = prices.last_change(db, h.asset)[0]
        if last is None:
            continue
        value = h.quantity * last
        total += value
        p = None if _known_non_fund(h.asset) else etf_svc.get_profile(db, h.asset.symbol)
        if p is not None and etf_svc.is_etf(p):
            etf_value += value
            covered = 0.0
            for c in p.holdings:
                add(c["symbol"], c["name"], value * c["weight"], p.symbol)
                covered += c["weight"]
            if covered < 1:
                add(f"其他（{p.symbol}）", "前十大以外成分股", value * (1 - covered), p.symbol)
        else:
            add(h.asset.symbol, h.asset.name, value, "直接持有")
    rows = sorted(exposure.values(), key=lambda e: -e["value"])
    for r in rows:
        r["weight"] = r["value"] / total if total else 0
    overlaps = [r for r in rows if len(r["via"]) > 1 and not r["symbol"].startswith("其他")]
    return LookthroughOut(
        total_value=total,
        etf_value=etf_value,
        exposures=rows,
        overlaps=[r["symbol"] for r in overlaps],
    )
