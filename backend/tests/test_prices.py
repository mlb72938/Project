"""行情更新：同時更新同一檔、來源缺收盤價。"""

import threading
import types
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import select, update

from app.config import get_settings
from app.crawler import jobs, tw_market
from app.database import SessionLocal, engine
from app.models import Asset, PriceBar, TwIndustryIndex, TwSecurity
from app.services import market_data, prices

DAYS = pd.to_datetime(["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"])


def _raw(last_close=np.nan, factor=1.0):
    """Yahoo 的原始格式。factor：12-11 之後若有除息，之前各日的還原係數"""
    close = np.array([91.3, 90.45, 91.1, last_close])
    return pd.DataFrame(
        {
            "Open": [92.0, 90.15, 92.75, 87.45],
            "High": [92.5, 91.0, 92.75, 87.65],
            "Low": [91.0, 90.0, 90.65, 85.7],
            "Close": close,
            "Adj Close": close * factor,
            "Volume": [100, 200, 300, 400],
        },
        index=DAYS,
    )


@pytest.fixture()
def yahoo(monkeypatch):
    """可替換內容的 yfinance"""
    import yfinance as yf

    state = {"raw": _raw()}

    def ticker(_symbol):
        def history(**kw):
            assert kw["auto_adjust"] is False
            return state["raw"].copy()

        return types.SimpleNamespace(
            history=history, history_metadata={"currency": "TWD", "instrumentType": "ETF"}
        )

    monkeypatch.setattr(yf, "Ticker", ticker)
    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    return state


def _official(db, close=86.15, day=date(2026, 12, 11)):
    db.merge(
        TwSecurity(
            code="0050",
            market="TWSE",
            name="元大台灣50",
            close=close,
            quote_date=day,
            updated_at=datetime.now(UTC),
        )
    )
    db.commit()


def _bars(db, symbol="0050.TW"):
    rows = db.scalars(
        select(PriceBar).join(Asset).where(Asset.symbol == symbol).order_by(PriceBar.date)
    )
    return {b.date: b for b in rows}


def test_adjust_matches_dividend_factor_and_splits_out_unclosed_days():
    raw = _raw(last_close=86.15)
    raw.loc[DAYS[:2], "Adj Close"] *= 0.98  # 12-10 除息：之前的價格乘上係數
    frame, unclosed = market_data._adjust(raw)
    assert unclosed.empty and len(frame) == 4
    assert frame["open"].iloc[0] == pytest.approx(92.0 * 0.98)
    assert frame["close"].iloc[1] == pytest.approx(90.45 * 0.98)
    assert frame["close"].iloc[2] == pytest.approx(91.1)

    frame, unclosed = market_data._adjust(_raw())
    assert list(frame.index) == [d.date() for d in DAYS[:3]]
    assert list(unclosed.index) == [date(2026, 12, 11)]
    assert unclosed["open"].iloc[0] == pytest.approx(87.45)


def test_missing_close_uses_official_price_and_survives_later_refreshes(client, yahoo):
    with SessionLocal() as db:
        _official(db)
        asset = prices.ensure_asset(db, "0050.TW")
        bar = _bars(db)[date(2026, 12, 11)]
        assert (bar.open, bar.high, bar.low) == pytest.approx((87.45, 87.65, 85.7))
        assert bar.close == pytest.approx(86.15) and bar.volume == 400

        # 官方資料往前推進、Yahoo 仍缺那一天，而且之後除息：沿用補上的值，並按同一比例還原
        _official(db, close=85.0, day=date(2026, 12, 14))
        yahoo["raw"] = _raw(factor=0.98)
        raw = yahoo["raw"]
        raw.loc[pd.Timestamp("2026-12-14")] = [85.0, 86.0, 84.0, 85.0, 85.0, 500]
        raw.loc[DAYS[3], ["Close", "Adj Close"]] = np.nan
        prices.refresh_prices(db, asset)
        first = _bars(db)[date(2026, 12, 11)].close
        prices.refresh_prices(db, asset)  # 重複更新不會一直累乘
        assert _bars(db)[date(2026, 12, 11)].close == pytest.approx(first)
        assert first == pytest.approx(86.15)  # 後一天（12-14）的係數是 1

        # Yahoo 補齊後以 Yahoo 為準
        yahoo["raw"] = _raw(last_close=86.2)
        prices.refresh_prices(db, asset)
        assert _bars(db)[date(2026, 12, 11)].close == pytest.approx(86.2)


def test_filled_close_is_rescaled_after_a_dividend(client, yahoo):
    with SessionLocal() as db:
        _official(db)
        asset = prices.ensure_asset(db, "0050.TW")
        raw = _raw()
        raw.loc[pd.Timestamp("2026-12-14")] = [85.0, 86.0, 84.0, 85.0, 85.0 * 0.98, 500]
        yahoo["raw"] = raw  # 12-14 之後才除息：12-11 也要乘上 0.98
        _official(db, close=85.0, day=date(2026, 12, 14))
        for _ in range(2):
            prices.refresh_prices(db, asset)
            bar = _bars(db)[date(2026, 12, 11)]
            assert bar.close == pytest.approx(86.15 * 0.98)
            assert bar.open == pytest.approx(87.45 * 0.98)


def test_missing_close_without_official_price_stays_missing(client, yahoo):
    with SessionLocal() as db:
        _official(db, day=date(2026, 12, 10))  # 官方還沒公布 12-11
        prices.ensure_asset(db, "0050.TW")
        assert max(_bars(db)) == date(2026, 12, 10)


def test_fake_bar_on_a_closed_day_is_dropped(client, yahoo):
    """休市日的假行情（成交量 0、價格不動）去掉；停牌等真正交易日的同類行情要保留"""
    raw = _raw(last_close=86.15)
    for day in DAYS[1:3]:  # 12-09 停牌，12-10 休市
        raw.loc[day, ["Open", "High", "Low", "Close", "Adj Close"]] = 91.3
        raw.loc[day, "Volume"] = 0
    yahoo["raw"] = raw
    halted, closed, traded = date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11)
    with SessionLocal() as db:
        asset = prices.ensure_asset(db, "0050.TW")
        assert closed in _bars(db)  # 還沒有休市標記：先照來源寫入

        db.add(TwIndustryIndex(name=tw_market.CLOSED, date=closed, close=0.0))
        # 標記和實際成交矛盾時，以有成交量的行情為準
        db.add(TwIndustryIndex(name=tw_market.CLOSED, date=traded, close=0.0))
        db.commit()
        prices.refresh_prices(db, asset)
        assert set(_bars(db)) == {date(2026, 12, 8), halted, traded}

        us = prices.ensure_asset(db, "SPY")  # 其他市場不看台股的休市日
        assert closed in _bars(db, us.symbol)


def test_crawler_refreshes_when_official_day_is_missing(client, yahoo):
    """官方已有 12-11 收盤價、我們只到 12-10：不等 12 小時就更新，但同一檔至少隔 2 小時"""
    client.post("/api/assets", json={"symbol": "0050.TW"})
    with SessionLocal() as db:
        assert max(_bars(db)) == date(2026, 12, 10)
        # 其他商品已有更新的日期（加密貨幣週末也有行情）：每一檔只能和自己的最新一天比
        btc = Asset(symbol="BTC-USD", name="BTC", asset_type="crypto", updated_at=datetime.now(UTC))
        db.add(btc)
        db.flush()
        ohlc = {"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0}
        db.add(PriceBar(asset_id=btc.id, date=date(2026, 12, 12), **ohlc))
        _official(db)
        assert jobs.refresh_watched_prices(db).items == 0  # 剛更新過
        db.execute(update(Asset).values(updated_at=datetime.now(UTC) - timedelta(hours=3)))
        db.commit()
        assert jobs.refresh_watched_prices(db).items == 1
        assert _bars(db)[date(2026, 12, 11)].close == pytest.approx(86.15)
        db.execute(update(Asset).values(updated_at=datetime.now(UTC) - timedelta(hours=3)))
        db.commit()
        assert jobs.refresh_watched_prices(db).items == 0  # 已經有最新一天


@pytest.mark.skipif(engine.dialect.name == "sqlite", reason="SQLite 沒有列鎖，同時寫入會整個鎖住")
def test_concurrent_refresh_of_the_same_asset(client):
    """個股頁同時送出的請求都會更新過期行情：以前後到的會撞到 uq_price_asset_date 而回 500"""
    client.post("/api/assets", json={"symbol": "AAPL"})
    errors = []

    def refresh(barrier):
        with SessionLocal() as db:
            try:
                asset = prices.get_asset(db, "AAPL")
                barrier.wait()
                prices.load_close(db, asset)
            except Exception as exc:  # noqa: BLE001 - 收集後一起檢查
                errors.append(exc)

    for _ in range(3):
        with SessionLocal() as db:
            db.execute(update(Asset).values(updated_at=datetime.now(UTC) - timedelta(days=2)))
            db.commit()
        barrier = threading.Barrier(4)
        threads = [threading.Thread(target=refresh, args=(barrier,)) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert errors == []
