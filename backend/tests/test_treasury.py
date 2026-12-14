"""美國國債殖利率（tests/samples/treasury_yields.xml：2026-12-09～11 的真實回應）"""

from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from app.config import get_settings
from app.crawler import jobs, treasury
from app.database import SessionLocal
from app.models import MarketIndicator

SAMPLE = (Path(__file__).parent / "samples" / "treasury_yields.xml").read_bytes()
EMPTY = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>x</title></feed>'
SYMBOLS = [m[0] for m in treasury.MATURITIES]


def _older(content: bytes) -> bytes:
    """把樣本改成去年底的日期；1.5 個月期當時還沒有公布"""
    text = content.decode().replace("2026-12-", "2025-12-")
    return text.replace("BC_1_5MONTH", "NOT_PUBLISHED").encode()


@pytest.fixture()
def official(monkeypatch):
    """改用正式來源，回應由 replies[年份] 決定"""
    replies = {2025: _older(SAMPLE), 2026: SAMPLE}
    years: list[int] = []

    def request(c, method, url, interval, params):
        assert url == treasury.URL and params["data"] == "daily_treasury_yield_curve"
        years.append(params["field_tdr_date_value"])
        return httpx.Response(200, content=replies[params["field_tdr_date_value"]])

    class Today(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 14, 7, tzinfo=UTC)

    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    monkeypatch.setattr(treasury.http, "request", request)
    monkeypatch.setattr(treasury, "datetime", Today)
    return replies, years


def test_parse_official_xml():
    frame = treasury.parse(SAMPLE)
    assert list(frame.columns) == SYMBOLS
    assert list(frame.index) == [date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)]
    last = frame.iloc[-1]
    assert last["UST1M"] == 4.29 and last["UST3M"] == 4.37 and last["UST2Y"] == 4.74
    assert last["UST10Y"] == 4.88 and last["UST20Y"] == 5.30 and last["UST30Y"] == 5.26
    assert not frame.isna().any().any()


def test_refresh_replaces_yahoo_rates(client, official):
    _, years = official
    with SessionLocal() as db:
        for symbol, category in (("^TNX", "rate"), ("^VIX", "volatility")):
            db.add(
                MarketIndicator(
                    symbol=symbol,
                    name=symbol,
                    category=category,
                    last=4.2,
                    updated_at=datetime.now(UTC),
                )
            )
        db.commit()
        run = jobs.refresh_treasury_yields(db)
        assert run.status == "success" and run.items == 14
        rows = {r.symbol: r for r in db.scalars(select(MarketIndicator))}
    assert years == [2025, 2026]
    assert "^TNX" not in rows and "^VIX" in rows  # 只移除舊的利率
    y10 = rows["UST10Y"]
    assert y10.last == 4.88 and y10.data_source == "treasury"
    assert y10.change_1d == -0.05  # 4.93 → 4.88：差額（百分點），不是漲跌幅
    assert y10.change_ytd == 0  # 與去年最後一天（同一份樣本）相同
    assert rows["UST1.5M"].change_ytd is None  # 去年還沒有這個天期

    ov = client.get("/api/market/overview").json()
    assert [i["symbol"] for i in ov["indicators"] if i["category"] == "rate"] == SYMBOLS
    assert ov["yield_spread_10y_3m"] == pytest.approx(0.51)
    assert any("10Y-3M = +0.51%" in h for h in ov["highlights"])


def test_new_year_uses_last_years_rows(anon, official):
    """年初還沒有今年的資料：照去年的最後一天顯示"""
    replies, _ = official
    replies[2026] = EMPTY
    with SessionLocal() as db:
        assert jobs.refresh_treasury_yields(db).items == 13
        row = db.scalar(select(MarketIndicator).where(MarketIndicator.symbol == "UST10Y"))
        assert row.last == 4.88


def test_empty_feed_keeps_existing_rates(anon, official):
    replies, _ = official
    with SessionLocal() as db:
        jobs.refresh_treasury_yields(db)
        replies.update({2025: EMPTY, 2026: EMPTY})
        run = jobs.refresh_treasury_yields(db)
        assert run.status == "failed" and "美國財政部" in run.error
        assert len(db.scalars(select(MarketIndicator)).all()) == 14
