"""行情快取：從資料來源抓取並寫入 PostgreSQL，再由 DB 讀出做分析。"""

from datetime import UTC, datetime, timedelta

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Asset, PriceBar
from app.services.market_data import PERIOD_DAYS, fetch_history

FETCH_PERIOD = "5y"
STALE_AFTER = timedelta(hours=12)


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper()


def get_asset(db: Session, symbol: str) -> Asset | None:
    return db.scalar(select(Asset).where(Asset.symbol == normalize_symbol(symbol)))


def ensure_asset(db: Session, symbol: str, name: str = "", asset_type: str = "stock") -> Asset:
    """取得商品，若目錄中沒有就建立並抓取行情（失敗會回滾並拋出 MarketDataError）。"""
    asset = get_asset(db, symbol)
    if asset is not None:
        return asset
    asset = Asset(symbol=normalize_symbol(symbol), name=name, asset_type=asset_type)
    db.add(asset)
    db.commit()
    try:
        refresh_prices(db, asset)
    except Exception:
        db.rollback()
        db.delete(asset)
        db.commit()
        raise
    return asset


def refresh_prices(db: Session, asset: Asset) -> int:
    result = fetch_history(asset.symbol, FETCH_PERIOD)
    db.execute(delete(PriceBar).where(PriceBar.asset_id == asset.id))
    db.add_all(
        PriceBar(
            asset_id=asset.id,
            date=d,
            open=float(r.open),
            high=float(r.high),
            low=float(r.low),
            close=float(r.close),
            volume=int(r.volume),
        )
        for d, r in result.frame.iterrows()
    )
    if not asset.name or asset.name == asset.symbol:
        asset.name = result.name
    asset.currency = result.currency
    asset.data_source = result.source
    asset.updated_at = datetime.now(UTC)
    db.commit()
    return len(result.frame)


def _is_stale(asset: Asset) -> bool:
    if asset.updated_at is None:
        return True
    updated = asset.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    return datetime.now(UTC) - updated > STALE_AFTER


def load_prices(db: Session, asset: Asset, period: str | None = "1y") -> pd.DataFrame:
    """period=None 時回傳全部快取資料（技術指標需要較長的暖機區間）。"""
    if _is_stale(asset):
        refresh_prices(db, asset)
    rows = db.execute(
        select(
            PriceBar.date,
            PriceBar.open,
            PriceBar.high,
            PriceBar.low,
            PriceBar.close,
            PriceBar.volume,
        )
        .where(PriceBar.asset_id == asset.id)
        .order_by(PriceBar.date)
    ).all()
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])
    df = df.set_index("date")
    return df if period is None else df.tail(PERIOD_DAYS.get(period, 252))


def load_close(db: Session, asset: Asset, period: str = "1y") -> pd.Series:
    return load_prices(db, asset, period)["close"]


def last_change(db: Session, asset: Asset) -> tuple[float | None, float | None]:
    rows = db.scalars(
        select(PriceBar.close)
        .where(PriceBar.asset_id == asset.id)
        .order_by(PriceBar.date.desc())
        .limit(2)
    ).all()
    if not rows:
        return None, None
    if len(rows) == 1:
        return rows[0], None
    return rows[0], rows[0] / rows[1] - 1
