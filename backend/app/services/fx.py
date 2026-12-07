"""匯率換算：投資組合以使用者的基準幣別計算總值、權重、損益與風險。

匯率使用 yfinance 的貨幣對（例如 USDTWD=X），和一般商品一樣快取在 price_bars。
找不到直接報價時改用反向貨幣對（TWDUSD=X → 1 / USDTWD）。
部分交易所以輔幣報價（倫敦 GBp = 0.01 英鎊），換算時一併處理。

限制：持倉沒有記錄買進日期與當時匯率，成本以目前匯率換算，
因此基準幣別的損益只反映價格變化，不含匯率損益。
"""

import logging

import pandas as pd
from sqlalchemy.orm import Session

from app.services import prices
from app.services.market_data import MarketDataError

logger = logging.getLogger(__name__)

BASE_CURRENCIES = ("TWD", "USD", "JPY", "EUR", "HKD")
# 以輔幣報價的幣別：(主幣, 倍數)
MINOR_UNITS = {
    "GBp": ("GBP", 0.01),
    "GBX": ("GBP", 0.01),
    "ZAc": ("ZAR", 0.01),
    "ILA": ("ILS", 0.01),
}


def normalize(currency: str | None) -> tuple[str, float]:
    """回傳 (ISO 幣別, 換成主幣的倍數)"""
    cur = (currency or "USD").strip()
    if cur in MINOR_UNITS:
        return MINOR_UNITS[cur]
    return cur.upper(), 1.0


def pair(cur: str, base: str) -> str:
    return f"{cur}{base}=X"


class Converter:
    """同一個請求內共用的匯率換算（每個幣別只查一次）"""

    def __init__(self, db: Session, base: str):
        self.db = db
        self.base = base
        self._series: dict[str, pd.Series | None] = {}
        self.missing: set[str] = set()

    def _load(self, cur: str) -> pd.Series | None:
        """cur → base 的匯率序列（index 為日期）"""
        if cur not in self._series:
            self._series[cur] = None
            for sym, invert in ((pair(cur, self.base), False), (pair(self.base, cur), True)):
                try:
                    asset = prices.ensure_asset(self.db, sym, asset_type="fx")
                    close = prices.load_prices(self.db, asset, None)["close"]
                except MarketDataError as exc:
                    logger.info("匯率 %s 無法取得：%s", sym, exc)
                    continue
                close = close[close > 0]
                if not close.empty:
                    self._series[cur] = 1 / close if invert else close
                    break
        return self._series[cur]

    def rate(self, currency: str | None) -> float | None:
        """1 單位 currency 等於多少基準幣別；查不到時回傳 None 並記錄在 missing"""
        cur, mult = normalize(currency)
        if cur == self.base:
            return mult
        s = self._load(cur)
        if s is None:
            self.missing.add(cur)
            return None
        return float(s.iloc[-1]) * mult

    def rates(self) -> dict[str, float]:
        """本次用到的匯率（畫面顯示用）"""
        return {c: float(s.iloc[-1]) for c, s in self._series.items() if s is not None}

    def convert_close(self, close: pd.Series, currency: str | None) -> pd.Series | None:
        """把價格序列換成基準幣別（匯率依日期對齊，假日沿用前一天）"""
        cur, mult = normalize(currency)
        if cur == self.base:
            return close * mult if mult != 1 else close
        s = self._load(cur)
        if s is None:
            self.missing.add(cur)
            return None
        aligned = s.reindex(s.index.union(close.index)).sort_index().ffill().bfill()
        return close * aligned.reindex(close.index) * mult
