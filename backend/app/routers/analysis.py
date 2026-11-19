from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.routers.assets import get_asset_or_404
from app.schemas import AnalysisOut, CompareIn, CompareOut, Period
from app.security import get_current_user
from app.services import analytics, prices
from app.services.market_data import PERIOD_DAYS

router = APIRouter(
    prefix="/api/analysis", tags=["analysis"], dependencies=[Depends(get_current_user)]
)


@router.get("/{symbol}", response_model=AnalysisOut)
def analyze(
    symbol: str,
    period: Period = "1y",
    benchmark: str | None = Query(default=None, description="計算 Beta 的基準，如 SPY"),
    db: Session = Depends(get_db),
):
    asset = get_asset_or_404(db, symbol)
    # 以完整歷史計算指標（避免長天期均線前段空白），再截取所需區間
    full = prices.load_prices(db, asset, None)
    if len(full) < 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "資料不足，無法分析")
    ind = analytics.indicators(full).tail(PERIOD_DAYS[period])
    close = ind["close"]
    bench_close = None
    if benchmark:
        bench_close = prices.load_close(db, get_asset_or_404(db, benchmark), period)
    return AnalysisOut(
        symbol=asset.symbol,
        period=period,
        data_source=asset.data_source,
        metrics=analytics.compute_metrics(close, get_settings().risk_free_rate, bench_close),
        signals=analytics.signals(ind),
        series=analytics.indicator_records(ind),
    )


@router.post("/compare", response_model=CompareOut)
def compare(payload: CompareIn, db: Session = Depends(get_db)):
    rf = get_settings().risk_free_rate
    closes, metrics = {}, {}
    for sym in dict.fromkeys(prices.normalize_symbol(s) for s in payload.symbols):
        close = prices.load_close(db, get_asset_or_404(db, sym), payload.period)
        closes[sym] = close
        metrics[sym] = analytics.compute_metrics(close, rf)
    normalized, corr = analytics.compare(closes)
    return CompareOut(
        symbols=list(closes),
        period=payload.period,
        normalized=normalized,
        correlation=corr,
        metrics=metrics,
    )
