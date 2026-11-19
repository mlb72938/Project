"""行情資料來源：yfinance（真實）或 demo（可重現的模擬資料）。"""

import hashlib
import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.config import get_settings

logger = logging.getLogger(__name__)

PERIOD_DAYS = {"3mo": 63, "6mo": 126, "1y": 252, "2y": 504, "3y": 756, "5y": 1260}


class MarketDataError(Exception):
    pass


@dataclass
class FetchResult:
    frame: pd.DataFrame  # index: date, columns: open/high/low/close/volume
    name: str
    currency: str
    source: str


def _demo_history(symbol: str, period: str) -> FetchResult:
    """以 symbol 為種子產生幾何布朗運動價格，結果可重現。"""
    days = PERIOD_DAYS.get(period, 252)
    seed = int(hashlib.sha256(symbol.upper().encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    mu = rng.uniform(-0.05, 0.25) / 252
    sigma = rng.uniform(0.15, 0.6) / np.sqrt(252)
    start = rng.uniform(20, 500)
    rets = rng.normal(mu, sigma, days)
    close = start * np.exp(np.cumsum(rets))
    dates = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=days)
    spread = np.abs(rng.normal(0, sigma, days)) * close
    open_ = close * (1 + rng.normal(0, sigma / 2, days))
    frame = pd.DataFrame(
        {
            "open": open_,
            "high": np.maximum(open_, close) + spread,
            "low": np.minimum(open_, close) - spread,
            "close": close,
            "volume": rng.integers(1e5, 5e7, days),
        },
        index=dates.date,
    )
    return FetchResult(frame, f"{symbol.upper()} (Demo)", "USD", "demo")


def _yfinance_history(symbol: str, period: str) -> FetchResult:
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    df = ticker.history(period=period, interval="1d", auto_adjust=True)
    if df is None or df.empty:
        raise MarketDataError(f"查無 {symbol} 的行情資料")
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
    df.index = pd.to_datetime(df.index).date
    name, currency = symbol.upper(), "USD"
    try:
        info = ticker.fast_info
        currency = getattr(info, "currency", None) or currency
        name = (ticker.info or {}).get("shortName") or name
    except Exception:  # noqa: BLE001 - metadata is optional
        pass
    return FetchResult(df, name, currency, "yfinance")


def fetch_history(symbol: str, period: str = "1y") -> FetchResult:
    settings = get_settings()
    if settings.market_data_provider == "demo":
        return _demo_history(symbol, period)
    try:
        return _yfinance_history(symbol, period)
    except Exception as exc:
        if settings.fallback_to_demo:
            logger.warning("yfinance 取得 %s 失敗（%s），改用 demo 資料", symbol, exc)
            return _demo_history(symbol, period)
        raise MarketDataError(str(exc)) from exc
