from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import describe
from app.i18n import tr
from app.models import Asset, User, WatchlistItem
from app.schemas import AssetCreate, AssetOut, Period, PriceOut
from app.security import get_current_user
from app.services import prices
from app.services.market_data import MarketDataError, SymbolNotFound

router = APIRouter(prefix="/api/assets", tags=["assets"])


def to_out(db: Session, asset: Asset) -> AssetOut:
    last, chg = prices.last_change(db, asset)
    out = AssetOut.model_validate(asset)
    out.last_close, out.change_pct = last, chg
    return out


def ensure_asset_http(
    db: Session, symbol: str, name: str = "", asset_type: str | None = None
) -> Asset:
    """prices.ensure_asset，並把錯誤轉成 HTTP：查無代號 404、資料來源錯誤 502。"""
    try:
        return prices.ensure_asset(db, symbol, name, asset_type)
    except SymbolNotFound as exc:
        msg = tr("查無代號 {symbol}", symbol=exc.symbol)
        if exc.suggestions:
            msg += tr("，是否要找 {symbols}？", symbols=tr("、").join(exc.suggestions))
        raise HTTPException(status.HTTP_404_NOT_FOUND, msg) from exc
    except MarketDataError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, tr("資料來源暫時無法連線：{detail}", detail=describe(exc))
        ) from exc


def get_asset_or_404(db: Session, symbol: str) -> Asset:
    asset = prices.find_asset(db, symbol)
    if asset is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, tr("找不到商品 {symbol}，請先加入觀察清單", symbol=symbol)
        )
    return asset


def _watch_item(db: Session, user: User, asset: Asset) -> WatchlistItem | None:
    return db.scalar(
        select(WatchlistItem).where(
            WatchlistItem.user_id == user.id, WatchlistItem.asset_id == asset.id
        )
    )


@router.get("", response_model=list[AssetOut])
def list_watchlist(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    assets = db.scalars(
        select(Asset)
        .join(WatchlistItem)
        .where(WatchlistItem.user_id == user.id)
        .order_by(Asset.symbol)
    ).all()
    return [to_out(db, a) for a in assets]


@router.post("", response_model=AssetOut, status_code=status.HTTP_201_CREATED)
def add_to_watchlist(
    payload: AssetCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    asset = ensure_asset_http(db, payload.symbol, payload.name, payload.asset_type)
    if _watch_item(db, user, asset):
        raise HTTPException(
            status.HTTP_409_CONFLICT, tr("{symbol} 已在觀察清單中", symbol=asset.symbol)
        )
    db.add(WatchlistItem(user_id=user.id, asset_id=asset.id))
    db.commit()
    return to_out(db, asset)


@router.get("/{symbol}", response_model=AssetOut)
def get_asset(symbol: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return to_out(db, get_asset_or_404(db, symbol))


@router.delete("/{symbol}", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_watchlist(
    symbol: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    item = _watch_item(db, user, get_asset_or_404(db, symbol))
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, tr("{symbol} 不在觀察清單中", symbol=symbol))
    db.delete(item)
    db.commit()


@router.post("/{symbol}/refresh", response_model=AssetOut)
def refresh_asset(symbol: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    asset = get_asset_or_404(db, symbol)
    try:
        prices.refresh_prices(db, asset)
    except MarketDataError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, tr("更新失敗：{detail}", detail=describe(exc))
        ) from exc
    return to_out(db, asset)


@router.get("/{symbol}/prices", response_model=list[PriceOut])
def get_prices(
    symbol: str,
    period: Period = "1y",
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    df = prices.load_prices(db, get_asset_or_404(db, symbol), period)
    return [{"date": d, **row} for d, row in df.to_dict(orient="index").items()]
