from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.database import get_db
from app.models import Holding, User
from app.schemas import HoldingCreate, HoldingOut, HoldingUpdate, PortfolioSummary
from app.security import get_current_user
from app.services import analytics, prices
from app.services.market_data import MarketDataError

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


def _holding_out(h: Holding, last: float | None, total_value: float) -> HoldingOut:
    cost = h.quantity * h.avg_cost
    mv = h.quantity * last if last is not None else None
    pnl = mv - cost if mv is not None else None
    return HoldingOut(
        id=h.id,
        symbol=h.asset.symbol,
        name=h.asset.name,
        quantity=h.quantity,
        avg_cost=h.avg_cost,
        note=h.note,
        last_price=last,
        market_value=mv,
        cost_basis=cost,
        unrealized_pnl=pnl,
        unrealized_pnl_pct=pnl / cost if pnl is not None and cost else None,
        weight=mv / total_value if mv is not None and total_value else None,
    )


def _own_holding(db: Session, user: User, holding_id: int) -> Holding:
    h = db.get(Holding, holding_id)
    if h is None or h.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "找不到持倉")
    return h


@router.get("", response_model=PortfolioSummary)
def summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    holdings = db.scalars(
        select(Holding)
        .where(Holding.user_id == user.id)
        .options(selectinload(Holding.asset))
        .order_by(Holding.id)
    ).all()
    lasts = {h.id: prices.last_change(db, h.asset)[0] for h in holdings}
    total_value = sum(h.quantity * lasts[h.id] for h in holdings if lasts[h.id] is not None)
    total_cost = sum(h.quantity * h.avg_cost for h in holdings)
    outs = [_holding_out(h, lasts[h.id], total_value) for h in holdings]

    # 依市值權重計算組合年化波動與夏普值（同一商品多筆持倉合併）
    weights: dict[str, float] = {}
    closes = {}
    for o, h in zip(outs, holdings, strict=True):
        if o.weight:
            weights[o.symbol] = weights.get(o.symbol, 0) + o.weight
            closes.setdefault(o.symbol, prices.load_close(db, h.asset, "1y"))
    vol, sharpe = analytics.portfolio_risk(closes, weights, get_settings().risk_free_rate)

    pnl = total_value - total_cost
    return PortfolioSummary(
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
    try:
        asset = prices.ensure_asset(db, payload.symbol)
    except MarketDataError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    h = Holding(
        user_id=user.id,
        asset=asset,
        quantity=payload.quantity,
        avg_cost=payload.avg_cost,
        note=payload.note,
    )
    db.add(h)
    db.commit()
    return _holding_out(h, prices.last_change(db, asset)[0], 0)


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
    return _holding_out(h, prices.last_change(db, h.asset)[0], 0)


@router.delete("/holdings/{holding_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_holding(
    holding_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    db.delete(_own_holding(db, user, holding_id))
    db.commit()
