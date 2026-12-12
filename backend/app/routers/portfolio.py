from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.crawler import tw_dividends
from app.database import get_db
from app.i18n import tr
from app.models import Holding, User, WatchlistItem
from app.routers.assets import ensure_asset_http
from app.routers.tw import event_out, taipei_today
from app.schemas import (
    DividendEventOut,
    HoldingCreate,
    HoldingOut,
    HoldingUpdate,
    OptimizeIn,
    OptimizeOut,
    PortfolioSummary,
)
from app.security import get_current_user
from app.services import analytics, fx, optimizer, prices, sector

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


def _holding_out(
    h: Holding, last: float | None, rate: float | None, total_value: float
) -> HoldingOut:
    cost = h.quantity * h.avg_cost
    mv = h.quantity * last if last is not None else None
    pnl = mv - cost if mv is not None else None

    def base(x: float | None) -> float | None:
        return x * rate if x is not None and rate is not None else None

    mv_base = base(mv)
    return HoldingOut(
        id=h.id,
        symbol=h.asset.symbol,
        name=h.asset.name,
        quantity=h.quantity,
        avg_cost=h.avg_cost,
        note=h.note,
        currency=h.asset.currency or "USD",
        last_price=last,
        market_value=mv,
        cost_basis=cost,
        unrealized_pnl=pnl,
        unrealized_pnl_pct=pnl / cost if pnl is not None and cost else None,
        fx_rate=rate,
        market_value_base=mv_base,
        cost_basis_base=base(cost),
        unrealized_pnl_base=base(pnl),
        weight=mv_base / total_value if mv_base is not None and total_value else None,
    )


def _own_holding(db: Session, user: User, holding_id: int) -> Holding:
    h = db.get(Holding, holding_id)
    if h is None or h.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, tr("找不到持倉"))
    return h


@router.get("", response_model=PortfolioSummary)
def summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    holdings = db.scalars(
        select(Holding)
        .where(Holding.user_id == user.id)
        .options(selectinload(Holding.asset))
        .order_by(Holding.id)
    ).all()
    conv = fx.Converter(db, user.base_currency)
    # 先更新過期的行情，市值才不會是上次的價格（之後算波動時也會用到同一份資料）
    for asset in {h.asset_id: h.asset for h in holdings}.values():
        prices.ensure_fresh(db, asset)
    lasts = {h.id: prices.last_change(db, h.asset)[0] for h in holdings}
    rates = {h.id: conv.rate(h.asset.currency) for h in holdings}
    # 以基準幣別加總；查不到匯率的持倉不計入（畫面上列出缺少的幣別）
    total_value = sum(
        h.quantity * lasts[h.id] * rates[h.id]
        for h in holdings
        if lasts[h.id] is not None and rates[h.id] is not None
    )
    total_cost = sum(
        h.quantity * h.avg_cost * rates[h.id] for h in holdings if rates[h.id] is not None
    )
    outs = [_holding_out(h, lasts[h.id], rates[h.id], total_value) for h in holdings]

    # 依市值權重計算組合年化波動與夏普值（同一商品多筆持倉合併；價格先換成基準幣別）
    weights: dict[str, float] = {}
    closes = {}
    for o, h in zip(outs, holdings, strict=True):
        if o.weight and o.symbol not in closes:
            close = conv.convert_close(prices.load_close(db, h.asset, "1y"), h.asset.currency)
            if close is None:
                continue
            closes[o.symbol] = close
        if o.weight:
            weights[o.symbol] = weights.get(o.symbol, 0) + o.weight
    vol, sharpe = analytics.portfolio_risk(closes, weights, get_settings().risk_free_rate)

    pnl = total_value - total_cost
    return PortfolioSummary(
        base_currency=conv.base,
        fx_rates=conv.rates(),
        missing_fx=sorted(conv.missing),
        total_cost=total_cost,
        total_value=total_value,
        unrealized_pnl=pnl,
        unrealized_pnl_pct=pnl / total_cost if total_cost else 0.0,
        annualized_volatility=vol,
        sharpe_ratio=sharpe,
        holdings=outs,
    )


@router.post("/holdings", response_model=HoldingOut, status_code=status.HTTP_201_CREATED)
def add_holding(
    payload: HoldingCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    asset = ensure_asset_http(db, payload.symbol)
    h = Holding(
        user_id=user.id,
        asset=asset,
        quantity=payload.quantity,
        avg_cost=payload.avg_cost,
        note=payload.note,
    )
    db.add(h)
    db.commit()
    rate = fx.Converter(db, user.base_currency).rate(asset.currency)
    return _holding_out(h, prices.last_change(db, asset)[0], rate, 0)


@router.patch("/holdings/{holding_id}", response_model=HoldingOut)
def update_holding(
    holding_id: int,
    payload: HoldingUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    h = _own_holding(db, user, holding_id)
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(h, k, v)
    db.commit()
    rate = fx.Converter(db, user.base_currency).rate(h.asset.currency)
    return _holding_out(h, prices.last_change(db, h.asset)[0], rate, 0)


@router.delete("/holdings/{holding_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_holding(
    holding_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    db.delete(_own_holding(db, user, holding_id))
    db.commit()


@router.post("/optimize", response_model=OptimizeOut)
def optimize(
    payload: OptimizeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """效率前緣與資產配置比較（symbols 留空 = 使用目前持倉）。

    價格與市值都換成使用者的基準幣別：報酬與波動包含匯率變化，符合實際持有的感受。
    """
    holdings = db.scalars(
        select(Holding).where(Holding.user_id == user.id).options(selectinload(Holding.asset))
    ).all()
    conv = fx.Converter(db, user.base_currency)
    values: dict[str, float] = {}
    for h in holdings:
        last = prices.last_change(db, h.asset)[0]
        rate = conv.rate(h.asset.currency)
        if last is not None and rate is not None:
            values[h.asset.symbol] = values.get(h.asset.symbol, 0) + h.quantity * last * rate

    symbols = list(dict.fromkeys(prices.normalize_symbol(s) for s in payload.symbols)) or list(
        values
    )
    if len(symbols) < 2:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            tr("請選擇至少 2 檔商品，或先建立 2 檔以上的持倉"),
        )
    closes = {}
    for sym in symbols:
        asset = ensure_asset_http(db, sym)
        close = conv.convert_close(prices.load_close(db, asset, payload.period), asset.currency)
        if close is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                tr(
                    "{symbol} 的幣別 {currency} 無法換算成 {base}",
                    symbol=asset.symbol,
                    currency=asset.currency,
                    base=conv.base,
                ),
            )
        closes[asset.symbol] = close

    in_scope = {s: v for s, v in values.items() if s in closes}
    total = sum(in_scope.values())
    current = {s: v / total for s, v in in_scope.items()} if total else None
    rf = get_settings().risk_free_rate
    try:
        result = optimizer.optimize(closes, current, rf, payload.max_weight)
    except optimizer.OptimizationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, tr(str(exc))) from exc
    return OptimizeOut(
        **result,
        period=payload.period,
        risk_free=rf,
        base_currency=conv.base,
        total_value=total or None,
        advice=optimizer.portfolio_advice(result, total or None),
    )


@router.get("/dividends", response_model=list[DividendEventOut])
def dividends(
    days: int = 90,
    past: int = 30,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """持倉與觀察清單中台股的除權息（過去 past 天到未來 days 天），附持有股數與預估現金股利。

    只涵蓋台股（證交所、櫃買中心的除權息預告）；海外商品沒有官方的預告資料來源。
    """
    held: dict[str, float] = {}
    for h in db.scalars(
        select(Holding).where(Holding.user_id == user.id).options(selectinload(Holding.asset))
    ):
        if code := sector.tw_code(h.asset.symbol):
            held[code] = held.get(code, 0) + h.quantity
    watched = {
        code
        for item in db.scalars(
            select(WatchlistItem)
            .where(WatchlistItem.user_id == user.id)
            .options(selectinload(WatchlistItem.asset))
        )
        if (code := sector.tw_code(item.asset.symbol))
    }
    codes = sorted(set(held) | watched)
    if not codes:
        return []
    today = taipei_today()
    out = []
    for ev in tw_dividends.events(
        db, codes, today - timedelta(days=past), today + timedelta(days=days)
    ):
        qty = held.get(ev.code)
        est = qty * ev.cash_dividend if qty and ev.cash_dividend else None
        out.append(
            event_out(ev, quantity=qty, est_cash=est, source="holding" if qty else "watchlist")
        )
    return out
