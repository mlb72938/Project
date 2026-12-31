import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import market, validate
from app.database import get_db
from app.i18n import tk, tr
from app.models import NewsArticle, User
from app.routers.assets import get_asset_or_404
from app.schemas import AnalysisOut, CompareIn, CompareOut, Period, RatingOut, RiskOut
from app.security import get_current_user
from app.services import analytics, calibration, prices, rating, risk, sector
from app.services import chips as chips_svc
from app.services.market_data import MarketDataError, period_bars

logger = logging.getLogger(__name__)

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
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, tr("資料不足，無法分析"))
    ind = analytics.indicators(full).tail(period_bars(period))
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
        correlation_days=analytics.correlation_days(closes),
        metrics=metrics,
    )


def _benchmark_close(db: Session, symbol: str, benchmark: str | None):
    bench = (benchmark or risk.default_benchmark(symbol)).upper()
    if bench == symbol.upper():
        return None, None
    try:
        asset = prices.ensure_asset(db, bench)
        return bench, prices.load_prices(db, asset, None)["close"]
    except MarketDataError as exc:
        logger.warning("基準 %s 取得失敗：%s", bench, exc)
        return None, None


@router.get("/{symbol}/risk", response_model=RiskOut)
def risk_by_horizon(
    symbol: str,
    benchmark: str | None = Query(default=None, description="預設：台股用 ^TWII，其他用 ^GSPC"),
    window: int = Query(default=63, ge=20, le=252, description="滾動視窗（交易日）"),
    db: Session = Depends(get_db),
):
    """依 1M / 3M / 6M / 1Y / 3Y / 5Y 計算風險係數，並提供滾動波動、夏普、Beta、回撤。"""
    asset = get_asset_or_404(db, symbol)
    close = prices.load_prices(db, asset, None)["close"]
    if len(close) < 30:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, tr("資料不足，無法計算風險"))
    bench_sym, bench = _benchmark_close(db, asset.symbol, benchmark)
    rf = get_settings().risk_free_rate
    table = risk.horizon_table(close, bench, rf)
    one_year = next((r for r in table if r["horizon"] == "1Y"), table[-1] if table else None)
    return RiskOut(
        symbol=asset.symbol,
        benchmark=bench_sym,
        window=window,
        rr=one_year["rr"] if one_year else None,
        risk_level=one_year["risk_level"] if one_year else None,
        horizons=table,
        rolling=risk.rolling_series(close, bench, window, risk_free=rf),
    )


def _check_rating(db: Session, symbol: str, result: dict) -> None:
    """分數超出 0～100 或權重合計不為 1 代表計算有錯：
    記入資料品質紀錄，觸發 DataQualityErrors 告警。

    畫面照常顯示：這類錯誤來自程式，擋下評分不會讓結果變對，記錄下來才會被發現並修正。
    """
    issues = validate.check_rating(symbol, result)
    if not issues:
        return
    logger.error("評分 %s 驗證失敗：%s", symbol, "；".join(i.message for i in issues))
    try:
        validate.record(db, issues)
        db.commit()
    except Exception:  # 紀錄寫不進去也不影響回應
        db.rollback()
        logger.exception("評分 %s 的驗證結果寫入失敗", symbol)


@router.get("/{symbol}/rating", response_model=RatingOut)
def overall_rating(
    symbol: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """綜合評價：趨勢、動能、風險、估值、新聞情緒加權評分，並依投資期間給建議。"""
    asset = get_asset_or_404(db, symbol)
    full = prices.load_prices(db, asset, None)
    if len(full) < 60:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, tr("資料不足（至少需 60 個交易日）")
        )
    ind = analytics.indicators(full)

    exp = None
    if asset.asset_type in ("stock", "other"):
        try:
            exp = market.fetch_expectations(db, asset.symbol).data or None
        except Exception as exc:  # 估值資料取不到時排除此面向
            logger.warning("分析師資料 %s 取得失敗：%s", asset.symbol, exc)

    since = datetime.now(UTC) - timedelta(days=14)
    news_scores = list(
        db.scalars(
            select(NewsArticle.sentiment).where(
                NewsArticle.category == "symbol",
                NewsArticle.tag == asset.symbol,
                or_(NewsArticle.published_at >= since, NewsArticle.published_at.is_(None)),
            )
        )
    )
    bench_sym, bench = _benchmark_close(db, asset.symbol, None)
    # 產業：個股依產業調整基本面與估值門檻；ETF 依持股產業曝險計算產業趨勢
    info = sector.SectorInfo("", "", "none")
    if asset.asset_type in ("stock", "other"):
        info = sector.classify(db, asset, exp)
        db.commit()
    trends = sector.trends_for(db, asset, info)
    if asset.asset_type in ("etf", "fund") and trends:
        info = sector.SectorInfo("", tk("依持股產業曝險加權"), "holdings")
    # 籌碼只看台股個股（ETF 的法人買賣多為造市與申贖避險，改看申贖資料）
    chips_f = None
    code = sector.tw_code(asset.symbol)
    if code and asset.asset_type == "stock":
        chips_f = rating.chips_factor(
            chips_svc.summary(db, code), float(full["volume"].tail(20).sum())
        )
    result = rating.build_rating(
        ind,
        get_settings().risk_free_rate,
        exp,
        news_scores,
        bench=bench,
        bench_name=bench_sym,
        risk_profile=user.risk_profile,
        sector=info,
        trends=trends,
        history_key=(
            asset.symbol,
            str(ind.index[-1]),
            len(ind),
            bench_sym,
            str(bench.index[-1]) if bench is not None and len(bench) else None,
        ),
        chips=chips_f,
        calibration=calibration.summary(db),
    )
    _check_rating(db, asset.symbol, result)
    return RatingOut(symbol=asset.symbol, benchmark=bench_sym, **result)
