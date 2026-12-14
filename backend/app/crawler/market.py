"""市場整體概況與分析師預期數字。"""

import hashlib
import logging
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.i18n import tk
from app.models import AnalystSnapshot, MarketIndicator
from app.services import analytics
from app.services.market_data import fetch_history

logger = logging.getLogger(__name__)

# (symbol, 名稱, 類別)。美國國債殖利率另外由 treasury.py 抓財政部的資料
INSTRUMENTS: list[tuple[str, str, str]] = [
    ("^GSPC", "S&P 500", "index"),
    ("^IXIC", tk("那斯達克"), "index"),
    ("^DJI", tk("道瓊工業"), "index"),
    ("^SOX", tk("費城半導體"), "index"),
    ("^TWII", tk("台灣加權"), "index"),
    ("^N225", tk("日經 225"), "index"),
    ("^HSI", tk("恆生指數"), "index"),
    ("^VIX", tk("VIX 恐慌指數"), "volatility"),
    ("GC=F", tk("黃金"), "commodity"),
    ("CL=F", tk("WTI 原油"), "commodity"),
    ("HG=F", tk("銅"), "commodity"),
    ("DX-Y.NYB", tk("美元指數"), "fx"),
    ("TWD=X", tk("美元/台幣"), "fx"),
    ("JPY=X", tk("美元/日圓"), "fx"),
    ("BTC-USD", tk("比特幣"), "crypto"),
    ("ETH-USD", tk("以太幣"), "crypto"),
    ("XLK", tk("科技"), "sector"),
    ("SMH", tk("半導體"), "sector"),
    ("XLC", tk("通訊服務"), "sector"),
    ("XLY", tk("非必需消費"), "sector"),
    ("XLP", tk("必需消費"), "sector"),
    ("XLF", tk("金融"), "sector"),
    ("XLV", tk("醫療保健"), "sector"),
    ("XLI", tk("工業"), "sector"),
    ("XLE", tk("能源"), "sector"),
    ("XLB", tk("原物料"), "sector"),
    ("XLU", tk("公用事業"), "sector"),
    ("XLRE", tk("不動產"), "sector"),
]


def save_indicator(
    db: Session,
    symbol: str,
    name: str,
    category: str,
    close: pd.Series,
    source: str,
    now: datetime,
) -> None:
    row = db.scalar(select(MarketIndicator).where(MarketIndicator.symbol == symbol))
    if row is None:
        row = MarketIndicator(symbol=symbol)
        db.add(row)
    row.name, row.category = name, category
    row.last = float(close.iloc[-1])
    diff = category == "rate"  # 利率的變動用差額（百分點），其他用漲跌幅
    row.change_1d = analytics.period_change(close, 1, diff)
    row.change_1w = analytics.period_change(close, 5, diff)
    row.change_1m = analytics.period_change(close, 21, diff)
    row.change_3m = analytics.period_change(close, 63, diff)
    row.change_ytd = analytics.ytd_change(close, diff)
    row.spark = [round(float(v), 4) for v in close.tail(30)]
    row.data_source = source
    row.updated_at = now


def refresh_overview(db: Session) -> int:
    count = 0
    now = datetime.now(UTC)
    for symbol, name, category in INSTRUMENTS:
        try:
            res = fetch_history(symbol, "1y")
        except Exception as exc:  # 單一商品失敗不影響其他
            logger.warning("市場概況 %s 抓取失敗：%s", symbol, exc)
            continue
        close = res.frame["close"].astype(float)
        if close.empty:
            continue
        save_indicator(db, symbol, name, category, close, res.source, now)
        count += 1
    db.commit()
    return count


# ---------------------------------------------------------------- 分析師預期
EXPECTATION_KEYS = {
    "sector": "產業",
    "industry": "細產業",
    "targetMeanPrice": "目標價（平均）",
    "targetMedianPrice": "目標價（中位數）",
    "targetHighPrice": "目標價（最高）",
    "targetLowPrice": "目標價（最低）",
    "recommendationKey": "綜合評等",
    "recommendationMean": "評等分數（1 強力買進 ~ 5 賣出）",
    "numberOfAnalystOpinions": "分析師人數",
    "trailingPE": "本益比（近四季）",
    "forwardPE": "預估本益比",
    "trailingEps": "EPS（近四季）",
    "forwardEps": "預估 EPS",
    "pegRatio": "PEG",
    "priceToBook": "股價淨值比",
    "dividendYield": "殖利率",
    "earningsGrowth": "盈餘成長率",
    "revenueGrowth": "營收成長率",
    "marketCap": "市值",
    "returnOnEquity": "ROE",
    "profitMargins": "淨利率",
    "operatingMargins": "營業利益率",
    "debtToEquity": "負債權益比（%）",
    "currentRatio": "流動比率",
    "freeCashflow": "自由現金流",
    "currentPrice": "現價",
}


def _demo_expectations(symbol: str) -> dict:
    seed = int(hashlib.sha256(f"exp:{symbol}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    price = float(rng.uniform(20, 500))
    eps = price / rng.uniform(12, 40)
    return {
        "currentPrice": round(price, 2),
        "targetMeanPrice": round(price * rng.uniform(0.9, 1.3), 2),
        "targetHighPrice": round(price * rng.uniform(1.3, 1.6), 2),
        "targetLowPrice": round(price * rng.uniform(0.6, 0.9), 2),
        "recommendationKey": str(rng.choice(["strong_buy", "buy", "hold", "underperform"])),
        "numberOfAnalystOpinions": int(rng.integers(3, 45)),
        "trailingEps": round(eps, 2),
        "forwardEps": round(eps * rng.uniform(0.95, 1.25), 2),
        "trailingPE": round(price / eps, 2),
        "forwardPE": round(price / eps / rng.uniform(1.0, 1.2), 2),
        "returnOnEquity": round(float(rng.uniform(-0.05, 0.4)), 3),
        "profitMargins": round(float(rng.uniform(-0.05, 0.35)), 3),
        "debtToEquity": round(float(rng.uniform(10, 200)), 1),
        "currentRatio": round(float(rng.uniform(0.6, 3)), 2),
        "revenueGrowth": round(float(rng.uniform(-0.1, 0.4)), 3),
        "freeCashflow": float(rng.uniform(-1e9, 5e10)),
        "sector": str(rng.choice(["Technology", "Financial Services", "Healthcare", "Utilities"])),
    }


def _yfinance_expectations(symbol: str) -> dict:
    import yfinance as yf

    t = yf.Ticker(symbol)
    info = t.info or {}
    data = {k: info[k] for k in EXPECTATION_KEYS if info.get(k) is not None}
    for k in ("trailingPE", "forwardPE", "pegRatio"):  # 虧損或異常值（如 ETF 的 -4011）不顯示
        v = data.get(k)
        if isinstance(v, (int, float)) and not 0 < v < 1000:
            data.pop(k)
    try:  # 財報日與 EPS / 營收預估
        cal = t.calendar or {}
        for src, dst in [
            ("Earnings Date", "earningsDate"),
            ("Earnings Average", "epsEstimateAvg"),
            ("Earnings High", "epsEstimateHigh"),
            ("Earnings Low", "epsEstimateLow"),
            ("Revenue Average", "revenueEstimateAvg"),
        ]:
            v = cal.get(src)
            if v is None:
                continue
            if isinstance(v, list):
                v = [str(x) for x in v]
            data[dst] = v if isinstance(v, (int, float, list, str)) else str(v)
    except Exception:  # noqa: BLE001
        pass
    return data  # 可能為空：ETF、加密貨幣通常沒有分析師資料


def fetch_expectations(db: Session, symbol: str, max_age_hours: int = 6) -> AnalystSnapshot:
    symbol = symbol.upper()
    snap = db.get(AnalystSnapshot, symbol)
    now = datetime.now(UTC)
    if snap is not None:
        fetched = snap.fetched_at if snap.fetched_at.tzinfo else snap.fetched_at.replace(tzinfo=UTC)
        if (now - fetched).total_seconds() < max_age_hours * 3600:
            return snap

    settings = get_settings()
    source = "demo"
    if settings.market_data_provider == "demo":
        data = _demo_expectations(symbol)
    else:
        try:
            # 「查無資料」回傳空 dict（不用模擬資料填補）；只有連線失敗才退回 demo
            data, source = _yfinance_expectations(symbol), "yfinance"
        except Exception as exc:
            if not settings.fallback_to_demo:
                raise
            logger.warning("分析師資料 %s 抓取失敗（%s），改用 demo", symbol, exc)
            data = _demo_expectations(symbol)

    if snap is None:
        snap = AnalystSnapshot(symbol=symbol)
        db.add(snap)
    snap.data, snap.data_source, snap.fetched_at = data, source, now
    try:
        db.commit()
    except IntegrityError:
        # 另一個請求同時建立了同一檔的資料：改用已寫入的那一筆
        db.rollback()
        if existing := db.get(AnalystSnapshot, symbol):
            return existing
        raise
    return snap
