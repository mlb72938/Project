"""ETF 成分股、產業權重、費用率（yfinance funds_data；離線時用 demo 資料）。

注意：Yahoo 只提供「前十大持股」，重疊度與穿透分析都以前十大為基礎，畫面上會標示。
"""

import hashlib
import logging
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import twse
from app.i18n import tk
from app.models import EtfProfile

logger = logging.getLogger(__name__)

SECTOR_LABEL = {
    "technology": tk("科技"),
    "financial_services": tk("金融"),
    "healthcare": tk("醫療保健"),
    "consumer_cyclical": tk("非必需消費"),
    "consumer_defensive": tk("必需消費"),
    "communication_services": tk("通訊服務"),
    "industrials": tk("工業"),
    "energy": tk("能源"),
    "basic_materials": tk("原物料"),
    "utilities": tk("公用事業"),
    "realestate": tk("不動產"),
}
ASSET_CLASS_LABEL = {
    "stockPosition": tk("股票"),
    "bondPosition": tk("債券"),
    "cashPosition": tk("現金"),
    "preferredPosition": tk("特別股"),
    "convertiblePosition": tk("可轉債"),
    "otherPosition": tk("其他"),
}


class NotAnEtf(ValueError):
    pass


_DEMO_POOL = [
    ("AAPL", "Apple Inc"),
    ("MSFT", "Microsoft Corp"),
    ("NVDA", "NVIDIA Corp"),
    ("AMZN", "Amazon.com Inc"),
    ("GOOGL", "Alphabet Inc"),
    ("META", "Meta Platforms"),
    ("AVGO", "Broadcom Inc"),
    ("TSLA", "Tesla Inc"),
    ("JPM", "JPMorgan Chase"),
    ("LLY", "Eli Lilly"),
    ("V", "Visa Inc"),
    ("XOM", "Exxon Mobil"),
    ("UNH", "UnitedHealth"),
    ("COST", "Costco"),
    ("2330.TW", "台積電"),
    ("2454.TW", "聯發科"),
    ("2317.TW", "鴻海"),
    ("2308.TW", "台達電"),
    ("2891.TW", "中信金"),
    ("2882.TW", "國泰金"),
]


def _demo_profile(symbol: str) -> dict:
    seed = int(hashlib.sha256(f"etf:{symbol}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    idx = rng.choice(len(_DEMO_POOL), 10, replace=False)
    raw = np.sort(rng.dirichlet(np.ones(10) * 0.8))[::-1] * rng.uniform(0.35, 0.7)
    sectors = rng.dirichlet(np.ones(len(SECTOR_LABEL)) * 0.7)
    return {
        "name": f"{symbol} (Demo)",
        "family": "Demo Asset Management",
        "category": "Demo",
        "expense_ratio": round(float(rng.uniform(0.0003, 0.008)), 5),
        "total_assets": float(rng.uniform(1e8, 5e11)),
        "turnover": round(float(rng.uniform(0.02, 0.6)), 3),
        "holdings": [
            {"symbol": _DEMO_POOL[i][0], "name": _DEMO_POOL[i][1], "weight": round(float(w), 5)}
            for i, w in zip(idx, raw, strict=True)
        ],
        "sector_weights": dict(
            zip(SECTOR_LABEL, (round(float(x), 4) for x in sectors), strict=True)
        ),
        "asset_classes": {"stockPosition": 0.99, "cashPosition": 0.01},
        "data_source": "demo",
    }


def _yfinance_profile(symbol: str) -> dict:
    import yfinance as yf

    t = yf.Ticker(symbol)
    info = {}
    try:
        info = t.info or {}
    except Exception:  # noqa: BLE001 - info 偶爾失敗，不影響後續判斷
        pass
    if info.get("quoteType") and info["quoteType"] not in ("ETF", "MUTUALFUND"):
        raise NotAnEtf(f"{symbol} 是 {info['quoteType']}，不是 ETF")
    fd = t.funds_data
    try:
        top = fd.top_holdings
    except Exception as exc:
        # 一般股票會丟出「No Fund data found」：視為非 ETF，而不是連線錯誤（避免被當成 ETF 用模擬資料填補）
        if "fund data" in str(exc).lower():
            raise NotAnEtf(f"{symbol} 不是 ETF") from exc
        raise
    if top is None or top.empty:
        raise NotAnEtf(f"{symbol} 不是 ETF 或查無成分股資料")
    holdings = [
        {
            "symbol": str(sym),
            "name": str(row.get("Name", "")),
            "weight": round(float(row.get("Holding Percent", 0) or 0), 6),
        }
        for sym, row in top.iterrows()
    ]
    overview = fd.fund_overview or {}
    expense = turnover = assets = None
    try:
        ops = fd.fund_operations
        col = ops[symbol] if symbol in ops.columns else ops.iloc[:, 0]
        expense = col.get("Annual Report Expense Ratio")
        turnover = col.get("Annual Holdings Turnover")
        assets = col.get("Total Net Assets")
    except Exception:  # noqa: BLE001 - 營運資料是選填
        pass
    name = info.get("shortName") or info.get("longName") or symbol

    def num(v):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return None if np.isnan(v) else v

    return {
        "name": name,
        "family": overview.get("family") or "",
        "category": overview.get("categoryName") or "",
        "expense_ratio": num(expense),
        "total_assets": num(assets) * 1e6 if num(assets) else None,  # Yahoo 以百萬為單位
        "turnover": num(turnover),
        "holdings": holdings,
        "sector_weights": {
            k: round(float(v), 5) for k, v in (fd.sector_weightings or {}).items() if v is not None
        },
        "asset_classes": {
            k: round(float(v), 5) for k, v in (fd.asset_classes or {}).items() if v is not None
        },
        "data_source": "yfinance",
    }


def fetch_profile(symbol: str) -> dict:
    """抓取 ETF 資料。真實模式下失敗就拋出例外，不用模擬持股填補（見 get_profile 的快取處理）。"""
    if get_settings().market_data_provider == "demo":
        return _demo_profile(symbol)
    return _yfinance_profile(symbol)


def get_profile(
    db: Session, symbol: str, max_age_hours: int | None = None, force: bool = False
) -> EtfProfile:
    """取得 ETF 資料（含快取）。非 ETF 也會快取（holdings 為空），避免重複查詢。"""
    symbol = symbol.strip().upper()
    max_age = max_age_hours or get_settings().etf_refresh_hours
    row = db.get(EtfProfile, symbol)
    now = datetime.now(UTC)
    if row is not None and not force:
        fetched = row.fetched_at if row.fetched_at.tzinfo else row.fetched_at.replace(tzinfo=UTC)
        if now - fetched < timedelta(hours=max_age):
            return row
    try:
        data = fetch_profile(symbol)
    except NotAnEtf:
        data = {
            "name": symbol,
            "holdings": [],
            "sector_weights": {},
            "asset_classes": {},
            "data_source": "none",
        }
    except Exception as exc:
        # 暫時抓不到：有舊資料就沿用（下次再更新），沒有才往上拋
        if row is None:
            raise
        db.rollback()
        logger.warning("ETF %s 更新失敗，沿用 %s 的快取：%s", symbol, row.fetched_at, exc)
        return row
    if row is None:
        row = EtfProfile(symbol=symbol)
        db.add(row)
    for k, v in data.items():
        setattr(row, k, v)
    # 台股 ETF 以官方名稱為準（Yahoo 給的是投信英文名稱）
    if official := twse.official_name(db, symbol):
        row.name = official
    row.fetched_at = now
    try:
        db.commit()
    except IntegrityError:
        # 另一個請求同時建立了同一檔 ETF 的資料（例如同時開啟 ETF 比較頁）：改用已寫入的那一筆
        db.rollback()
        existing = db.get(EtfProfile, symbol)
        if existing is None:
            raise
        return existing
    return row


def is_etf(profile: EtfProfile) -> bool:
    return bool(profile.holdings)


def concentration(profile) -> dict:
    """前十大集中度（profile 只需有 holdings 屬性；完整持股時只取前十大）"""
    w = sorted((h["weight"] for h in profile.holdings), reverse=True)[:10]
    if not w:
        return {"top10_weight": None, "top1_weight": None, "hhi_top10": None}
    return {
        "top10_weight": round(sum(w), 4),
        "top1_weight": round(max(w), 4),
        "hhi_top10": round(sum(x * x for x in w), 5),
    }


def overlap(a, b) -> float:
    """重疊度 = 共同持股權重取小者加總（台股 ETF 有持股張數時以完整持股計，否則以前十大計）"""
    wa = {h["symbol"]: h["weight"] for h in a.holdings}
    wb = {h["symbol"]: h["weight"] for h in b.holdings}
    return round(sum(min(wa[s], wb[s]) for s in wa.keys() & wb.keys()), 4)
