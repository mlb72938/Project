from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Asset
from app.schemas import AssetCreate, AssetOut, Period, PriceOut
from app.services import prices
from app.services.market_data import MarketDataError

router = APIRouter(prefix="/api/assets", tags=["assets"])


def _to_out(db: Session, asset: Asset) -> AssetOut:
    last, chg = prices.last_change(db, asset)
    out = AssetOut.model_validate(asset)
    out.last_close, out.change_pct = last, chg
    return out


def get_asset_or_404(db: Session, symbol: str) -> Asset:
    asset = prices.get_asset(db, symbol)
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"找不到商品 {symbol}，請先加入觀察清單")
    return asset


@router.get("", response_model=list[AssetOut])
def list_assets(db: Session = Depends(get_db)):
    assets = db.scalars(select(Asset).order_by(Asset.symbol)).all()
    return [_to_out(db, a) for a in assets]


@router.post("", response_model=AssetOut, status_code=status.HTTP_201_CREATED)
def create_asset(payload: AssetCreate, db: Session = Depends(get_db)):
    symbol = prices.normalize_symbol(payload.symbol)
    if prices.get_asset(db, symbol):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{symbol} 已在觀察清單中")
    asset = Asset(symbol=symbol, name=payload.name, asset_type=payload.asset_type)
    db.add(asset)
    db.commit()
    try:
        prices.refresh_prices(db, asset)
    except MarketDataError as exc:
        db.delete(asset)
        db.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return _to_out(db, asset)


@router.get("/{symbol}", response_model=AssetOut)
def get_asset(symbol: str, db: Session = Depends(get_db)):
    return _to_out(db, get_asset_or_404(db, symbol))


@router.delete("/{symbol}", status_code=status.HTTP_204_NO_CONTENT)
def delete_asset(symbol: str, db: Session = Depends(get_db)):
    db.delete(get_asset_or_404(db, symbol))
    db.commit()


@router.post("/{symbol}/refresh", response_model=AssetOut)
def refresh_asset(symbol: str, db: Session = Depends(get_db)):
    asset = get_asset_or_404(db, symbol)
    try:
        prices.refresh_prices(db, asset)
    except MarketDataError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return _to_out(db, asset)


@router.get("/{symbol}/prices", response_model=list[PriceOut])
def get_prices(symbol: str, period: Period = "1y", db: Session = Depends(get_db)):
    df = prices.load_prices(db, get_asset_or_404(db, symbol), period)
    return [{"date": d, **row} for d, row in df.to_dict(orient="index").items()]
