"""開發環境的示範資料：帳號、觀察清單、持倉、台股籌碼／除權息／主動式 ETF 持股、新聞、告警。

    cd backend && MARKET_DATA_PROVIDER=demo DATABASE_URL=... uv run python -m app.tools.seed_demo
    （make dev 會自動執行）

只在 demo 行情模式、且資料庫不是 5432（正式環境）時執行；重複執行不會重複建立。
"""

import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.crawler import holdings, market, treasury, tw_dividends
from app.crawler.holdings.base import Line, Snapshot
from app.database import SessionLocal
from app.models import (
    Alert,
    DataQualityIssue,
    Holding,
    NewsArticle,
    TwChip,
    TwEtfInfo,
    TwSecurity,
    User,
    WatchlistItem,
)
from app.security import hash_password
from app.services import prices

USERNAME, PASSWORD = "demo", "demo-pass-123"
WATCH = ["2330.TW", "AAPL", "0050.TW", "0056.TW", "SPY", "00981A.TW", "BTC-USD"]
HOLD = [("2330.TW", 1000, 600), ("AAPL", 20, 150), ("0056.TW", 5000, 30)]
TW_STOCKS = [
    ("2330", "台積電", "24", 1480.0),
    ("2317", "鴻海", "31", 210.0),
    ("2454", "聯發科", "24", 1500.0),
    ("3711", "日月光投控", "26", 160.0),
]
ACTIVE_ETFS = [
    ("00981A", "主動統一台股增長", "統一投信"),
    ("00403A", "主動統一升級50", "統一投信"),
    ("00982A", "主動群益台灣強棒", "群益投信"),
]
SAMPLES = Path(__file__).resolve().parents[2] / "tests" / "samples"


def _guard() -> None:
    s = get_settings()
    if s.market_data_provider != "demo":
        sys.exit("只在 MARKET_DATA_PROVIDER=demo 時執行（避免對真實資料來源送出請求）")
    url = make_url(s.database_url)
    if url.get_backend_name() == "postgresql" and (url.port or 5432) == 5432:
        sys.exit("DATABASE_URL 指向 5432（正式環境的資料庫），請改用開發資料庫（make dev 用 5434）")


def _user(db) -> User:
    user = db.scalar(select(User).where(User.username == USERNAME))
    if user is None:
        user = User(username=USERNAME, password_hash=hash_password(PASSWORD))
        db.add(user)
        db.commit()
    return user


def _portfolio(db, user: User) -> None:
    for sym in WATCH:
        asset = prices.ensure_asset(db, sym)
        if not db.scalar(
            select(WatchlistItem).where(
                WatchlistItem.user_id == user.id, WatchlistItem.asset_id == asset.id
            )
        ):
            db.add(WatchlistItem(user_id=user.id, asset_id=asset.id))
    if not db.scalar(select(Holding).where(Holding.user_id == user.id)):
        for sym, qty, cost in HOLD:
            asset = prices.ensure_asset(db, sym)
            db.add(Holding(user_id=user.id, asset_id=asset.id, quantity=qty, avg_cost=cost))
    db.commit()


def _tw_market(db) -> None:
    if db.scalar(select(TwSecurity).limit(1)):
        return
    now = datetime.now(UTC)
    rng = np.random.default_rng(3)
    for code, name, ind, close in TW_STOCKS:
        db.add(
            TwSecurity(
                code=code, market="TWSE", name=name, industry_code=ind, close=close, updated_at=now
            )
        )
    days = pd.bdate_range(end=date.today() - timedelta(days=1), periods=25).date
    margin = 26000
    for i, d in enumerate(days):
        for code, bias in (("2330", 1.0), ("2317", -1.0), ("2454", 0.3), ("3711", -0.2)):
            f = int(rng.normal(bias * 3_000_000, 4_000_000))
            t = int(rng.normal(bias * 500_000, 600_000))
            de = int(rng.normal(0, 800_000))
            margin += int(rng.normal(-50, 300)) if code == "2330" else 0
            db.add(
                TwChip(
                    code=code,
                    date=d,
                    market="TWSE",
                    foreign_net=f,
                    trust_net=t,
                    dealer_net=de,
                    total_net=f + t + de,
                    margin_balance=margin if code == "2330" else 10000 + i * 40,
                    margin_change=0,
                    short_balance=300 + i,
                    short_change=1,
                )
            )
    sample = SAMPLES / "twse_dividends.json"
    if sample.exists():
        tw_dividends.store(db, tw_dividends.parse_twse(json.loads(sample.read_text())))
    tw_dividends.store(
        db,
        [
            {
                "code": "0056",
                "ex_date": date.today() + timedelta(days=10),
                "kind": "息",
                "name": "元大高股息",
                "market": "TWSE",
                "cash_dividend": 0.866,
                "stock_dividend": None,
            }
        ],
    )
    for code, name, issuer in ACTIVE_ETFS:
        db.add(
            TwEtfInfo(
                code=code,
                symbol=f"{code}.TW",
                market="TWSE",
                name=name,
                category="國內成分證券主動式交易所交易基金(股票)",
                index_name="",
                issuer=issuer,
                manager="",
                units=1e9,
                nav=10.0,
                dividends=[],
                fetched_at=now,
            )
        )
    db.commit()
    d1, d2 = days[-2], days[-1]
    for etf, before, after in (
        (
            "00981A",
            {"2330": 1_000_000, "2317": 500_000, "3711": 200_000},
            {"2330": 1_250_000, "2317": 300_000, "3711": 260_000},
        ),
        ("00403A", {"2330": 800_000, "2454": 100_000}, {"2330": 900_000, "3711": 50_000}),
        ("00982A", {"2330": 600_000, "2317": 400_000}, {"2330": 640_000, "2317": 320_000}),
    ):
        for d, lines in ((d1, before), (d2, after)):
            snap = Snapshot(etf, d, [Line(c, "", n) for c, n in lines.items()], "fund", 1e9, "uni")
            holdings.store(db, snap, d2)
    db.commit()


def _news_and_ops(db) -> None:
    if db.scalar(select(NewsArticle).limit(1)):
        return
    now = datetime.now(UTC)
    news = [
        ("market", "台股", "台股收紅 外資連三日買超", 0.6),
        ("market", "美股", "美股走低 科技股回檔", -0.5),
        ("market", "日股", "日経平均は続伸、半導体株が上昇", 0.5),
        ("market", "Global", "Stocks rally as inflation cools", 0.5),
        ("industry", "半導體", "AI 伺服器需求強勁 半導體擴產", 0.7),
        ("symbol", "2330.TW", "台積電營收創新高", 0.8),
        ("symbol", "AAPL", "Apple shares slip after earnings miss", -0.5),
    ]
    for i, (cat, tag, title, senti) in enumerate(news):
        db.add(
            NewsArticle(
                title=title,
                url=f"https://example.com/demo/{i}",
                source="Demo",
                summary="",
                category=cat,
                tag=tag,
                sentiment=senti,
                published_at=now - timedelta(hours=i * 3),
            )
        )
    # 告警與資料驗證用正式的中文樣板，切換語言時可以看到翻譯
    db.add(
        Alert(
            fingerprint="demo-crawler",
            name="CrawlerFailing",
            severity="warning",
            status="firing",
            summary="爬蟲 market_news 近 24 小時失敗 6 次",
            description="來源網站可能變更格式或封鎖請求。",
            labels={},
        )
    )
    db.add(
        DataQualityIssue(
            dataset="tw_etf_info",
            rule="premium_extreme",
            severity="warning",
            subject="00679B",
            message="折溢價 +6.20%",
        )
    )
    db.commit()


def main() -> None:
    _guard()
    with SessionLocal() as db:
        user = _user(db)
        _portfolio(db, user)
        market.refresh_overview(db)
        treasury.refresh(db)
        _tw_market(db)
        _news_and_ops(db)
    print(f"示範資料就緒：帳號 {USERNAME}，密碼 {PASSWORD}")


if __name__ == "__main__":
    main()
