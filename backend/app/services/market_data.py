"""行情資料來源：yfinance（真實）或 demo（可重現的模擬資料）。"""

import hashlib
import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.config import get_settings
from app.errors import describe

logger = logging.getLogger(__name__)

# 各期間的日報酬筆數；n 筆報酬需要 n + 1 個收盤價，截取時用 period_bars()
PERIOD_DAYS = {"3mo": 63, "6mo": 126, "1y": 252, "2y": 504, "3y": 756, "5y": 1260}


def period_bars(period: str) -> int:
    """期間對應的收盤價筆數（多一筆當起點，和風險分頁、評分的區間一致）"""
    return PERIOD_DAYS.get(period, 252) + 1


class MarketDataError(Exception):
    pass


class SymbolNotFound(MarketDataError):
    """資料來源查無此代號（與暫時性的連線錯誤區分）。suggestions 為可能的正確代號。"""

    def __init__(self, symbol: str, suggestions: list[str] | None = None):
        self.symbol = symbol
        self.suggestions = suggestions or []
        hint = f"，是否要找 {'、'.join(self.suggestions)}？" if self.suggestions else ""
        super().__init__(f"查無代號 {symbol}{hint}")


@dataclass
class FetchResult:
    frame: pd.DataFrame  # index: date, columns: open/high/low/close/volume
    name: str
    currency: str
    source: str
    instrument_type: str | None = None  # yfinance：EQUITY / ETF / INDEX / CRYPTOCURRENCY / ...
    exchange: str = ""
    # 來源有開高低與成交量、但還沒有收盤價的日期（Yahoo 的台股 ETF 偶爾如此），不含在 frame 裡
    unclosed: pd.DataFrame | None = None


# 模擬資料的匯率水準（每 1 美元），讓 demo 模式的幣別換算接近真實
DEMO_PER_USD = {
    "USD": 1.0,
    "TWD": 32.0,
    "JPY": 150.0,
    "EUR": 0.92,
    "HKD": 7.8,
    "GBP": 0.79,
    "CNY": 7.2,
    "KRW": 1380.0,
    "AUD": 1.52,
    "CAD": 1.37,
    "CHF": 0.88,
    "SGD": 1.34,
}


def _demo_fx(symbol: str) -> tuple[float, str] | None:
    """USDTWD=X → (32.0, "TWD")；不認得的貨幣對回傳 None"""
    s = symbol.upper()
    if not s.endswith("=X") or len(s) != 8:
        return None
    a, b = s[:3], s[3:6]
    if a in DEMO_PER_USD and b in DEMO_PER_USD:
        return DEMO_PER_USD[b] / DEMO_PER_USD[a], b
    return None


def _demo_history(symbol: str, period: str) -> FetchResult:
    """以 symbol 為種子產生幾何布朗運動價格，結果可重現。"""
    days = PERIOD_DAYS.get(period, 252)
    seed = int(hashlib.sha256(symbol.upper().encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    mu = rng.uniform(-0.05, 0.25) / 252
    sigma = rng.uniform(0.15, 0.6) / np.sqrt(252)
    start = rng.uniform(20, 500)
    fx = _demo_fx(symbol)
    if fx is not None:  # 匯率：從真實水準附近開始，波動小、沒有趨勢
        start, mu, sigma = fx[0], 0.0, 0.05 / np.sqrt(252)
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
    tw = symbol.upper().endswith((".TW", ".TWO"))
    currency = fx[1] if fx else ("TWD" if tw else "USD")
    return FetchResult(frame, f"{symbol.upper()} (Demo)", currency, "demo")


def _adjust(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """還原除權息，並把「有開高低、缺收盤價」的日期分開回傳。

    不用 yfinance 的 auto_adjust：它以還原收盤價除以收盤價當係數，收盤價空白時整列都變成空白。
    """
    df = raw.rename(columns=str.lower)
    df.index = pd.to_datetime(df.index).date
    adjusted = df["adj close"] if "adj close" in df else df["close"]
    # 缺收盤價的日期沿用後一天的係數；最新一天還沒有後續除權息，係數是 1
    ratio = (adjusted / df["close"]).bfill().fillna(1.0)
    out = df[["open", "high", "low", "close"]].mul(ratio, axis=0).assign(volume=df["volume"])
    unclosed = out[out["close"].isna()].drop(columns="close").dropna()
    return out.dropna(), unclosed


def _yfinance_history(symbol: str, period: str) -> FetchResult:
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    df = ticker.history(period=period, interval="1d", auto_adjust=False)
    if df is None or df.empty:
        raise SymbolNotFound(symbol.upper())
    df, unclosed = _adjust(df)
    # chart API 的 metadata 已含名稱、幣別、商品類型，不需再呼叫較慢的 ticker.info
    meta = getattr(ticker, "history_metadata", None) or {}
    return FetchResult(
        df,
        meta.get("longName") or meta.get("shortName") or symbol.upper(),
        meta.get("currency") or "USD",
        "yfinance",
        instrument_type=meta.get("instrumentType"),
        exchange=meta.get("fullExchangeName") or meta.get("exchangeName") or "",
        unclosed=unclosed,
    )


def fetch_history(symbol: str, period: str = "1y") -> FetchResult:
    """抓取日 K。查無代號拋出 SymbolNotFound，其他錯誤拋出 MarketDataError。

    真實模式下不會改用模擬資料：查不到的代號若用模擬資料建立，會變成看起來正常的假商品；
    已快取的商品暫時抓不到時，由呼叫端保留舊資料（見 prices.load_prices）。
    """
    if get_settings().market_data_provider == "demo":
        return _demo_history(symbol, period)
    try:
        return _yfinance_history(symbol, period)
    except MarketDataError:
        raise
    except Exception as exc:
        raise MarketDataError(f"{symbol}：{describe(exc)}") from exc


def search_symbols(query: str, limit: int = 3) -> list[str]:
    """代號建議（例如 APPL → AAPL）。失敗時回傳空清單，不影響主要流程。"""
    if get_settings().market_data_provider == "demo":
        return []
    try:
        import yfinance as yf

        quotes = yf.Search(query, max_results=limit, news_count=0).quotes or []
        return [q["symbol"] for q in quotes if q.get("symbol")][:limit]
    except Exception as exc:  # noqa: BLE001 - 建議是選用功能
        logger.info("代號搜尋 %s 失敗：%s", query, exc)
        return []
