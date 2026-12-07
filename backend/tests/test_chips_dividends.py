"""台股籌碼（三大法人、融資融券）、除權息預告、主動式 ETF 動向與評分回測校準。"""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.config import get_settings
from app.crawler import holdings, tw_chips, tw_dividends
from app.crawler.holdings.base import Line, Snapshot
from app.database import SessionLocal
from app.models import (
    RatingCalibration,
    TwChip,
    TwDividendEvent,
    TwEtfInfo,
    TwIndustryIndex,
    TwSecurity,
)
from app.services import calibration, chips, rating
from app.services import holdings as svc

SAMPLES = Path(__file__).parent / "samples"  # 2026-12-04 實際回應縮減


def sample(name: str):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 解析


def test_parse_twse_institutional_and_margin():
    day, rows = tw_chips.parse_t86(sample("twse_t86_20261204.json"))
    assert day == date(2026, 12, 4) and set(rows) == {"2330", "0050", "00991A"}
    r = rows["00991A"]
    # 外資 = 外陸資（不含外資自營商）68,143,050 + 外資自營商 0
    assert r["foreign_net"] == 68_143_050 and r["trust_net"] == 0
    assert r["dealer_net"] == 17_424_174 and r["total_net"] == 85_567_224

    day, rows = tw_chips.parse_twse_margin(sample("twse_margin_20261204.json"))
    assert day == date(2026, 12, 4)
    m = rows["00400A"]
    assert m["margin_balance"] == 13_870 and m["margin_change"] == 13_870 - 14_482
    assert m["short_balance"] == 0 and m["short_change"] == 0
    assert tw_chips.parse_t86({"stat": "很抱歉，沒有符合條件的資料!"}) == (None, {})


def test_parse_tpex_chips():
    day, inst = tw_chips.parse_tpex_inst(sample("tpex_3insti.json"))
    assert day == date(2026, 12, 4)
    assert inst["00411A"]["foreign_net"] == -2_296_000 and inst["00411A"]["total_net"] == 1_071_415
    day, margin = tw_chips.parse_tpex_margin(sample("tpex_margin.json"))
    assert margin["00411A"]["margin_balance"] == 24_208
    assert margin["00411A"]["margin_change"] == 24_208 - 24_459


def test_parse_dividends():
    twse = tw_dividends.parse_twse(sample("twse_dividends.json"))
    tsmc = next(r for r in twse if r["code"] == "2330")
    assert tsmc["ex_date"] == date(2026, 12, 10) and tsmc["kind"] == "息"
    assert tsmc["cash_dividend"] == pytest.approx(7.000001)
    assert next(r for r in twse if r["code"] == "00401A")["cash_dividend"] is None  # 尚未公告
    tpex = tw_dividends.parse_tpex(sample("tpex_dividends.json"))
    assert tpex[0]["market"] == "TPEx" and tpex[0]["kind"] == "息" and tpex[0]["cash_dividend"] == 4


# ---------------------------------------------------------------- 寫入與回補


@pytest.fixture()
def real_mode(anon, monkeypatch):
    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    with SessionLocal() as db:
        # 交易日曆：12/1～12/4 有產業指數（12/3 休市）
        for d in (date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 4)):
            db.add(TwIndustryIndex(name="發行量加權股價指數", date=d, close=40000))
        db.add(TwIndustryIndex(name="__closed__", date=date(2026, 12, 3), close=0))
        db.commit()
        yield db


def test_refresh_merges_and_backfills(real_mode, monkeypatch):
    db = real_mode
    calls = []
    t86, margin = sample("twse_t86_20261204.json"), sample("twse_margin_20261204.json")

    def get_json(url, interval=1.0, **kw):
        calls.append((url, (kw.get("params") or {}).get("date")))
        d = (kw.get("params") or {}).get("date")
        if url == tw_chips.URL_TPEX_INST:
            return sample("tpex_3insti.json")
        if url == tw_chips.URL_TPEX_MARGIN:
            return sample("tpex_margin.json")
        if d != "20261204":  # 只有 12/4 有資料（其他天模擬尚未公布）
            return {"stat": "很抱歉，沒有符合條件的資料!"}
        return t86 if url == tw_chips.URL_T86 else margin

    monkeypatch.setattr(tw_chips.http, "get_json", get_json)
    monkeypatch.setattr(tw_chips, "MIN_TWSE_ROWS", 1)
    n = tw_chips.refresh(db, today=date(2026, 12, 5))
    assert n > 0
    row = db.get(TwChip, ("2330", date(2026, 12, 4)))
    assert row.total_net is not None and row.margin_balance == 26_601
    assert db.get(TwChip, ("00411A", date(2026, 12, 4))).market == "TPEx"
    # 依交易日曆查詢（新到舊），跳過休市的 12/3；每輪最多 MAX_QUERIES 次
    twse_days = [d for u, d in calls if u in (tw_chips.URL_T86, tw_chips.URL_MARGIN)]
    # 12/5 是週六：不查詢
    assert "20261203" not in twse_days and twse_days[:2] == ["20261204", "20261204"]
    assert len(twse_days) <= tw_chips.MAX_QUERIES
    assert tw_chips.pending(db, date(2026, 12, 5))  # 12/1、12/2 仍缺資料，下一輪繼續回補

    # 已完整的日期不再查詢
    calls.clear()
    tw_chips.refresh(db, today=date(2026, 12, 5))
    assert "20261204" not in [d for u, d in calls if u == tw_chips.URL_T86]


def test_refresh_rejects_truncated_twse_data(real_mode, monkeypatch):
    db = real_mode
    monkeypatch.setattr(
        tw_chips.http,
        "get_json",
        lambda url, interval=1.0, **kw: (
            []
            if "tpex" in url
            else sample("twse_t86_20261204.json")
            if url == tw_chips.URL_T86 and kw["params"]["date"] == "20261204"
            else {"stat": "沒有資料"}
        ),
    )
    tw_chips.refresh(db, today=date(2026, 12, 4))
    assert db.get(TwChip, ("2330", date(2026, 12, 4))) is None  # 只有 3 檔 < 500：不寫入
    from app.models import DataQualityIssue

    assert db.query(DataQualityIssue).filter_by(dataset="tw_chips", rule="rows_low").count() == 1


def test_dividend_store_keeps_announced_amount(anon):
    with SessionLocal() as db:
        row = {
            "code": "0056",
            "ex_date": date(2026, 12, 18),
            "kind": "息",
            "name": "元大高股息",
            "market": "TWSE",
            "cash_dividend": 1.07,
            "stock_dividend": None,
        }
        tw_dividends.store(db, [row])
        tw_dividends.store(db, [row | {"cash_dividend": None}])  # 之後的預告表沒有金額
        db.commit()
        assert db.get(TwDividendEvent, ("0056", date(2026, 12, 18), "息")).cash_dividend == 1.07


# ---------------------------------------------------------------- 彙總、排行與評分


def _chip(code, d, total, foreign=None, trust=0, margin=None):
    return TwChip(
        code=code,
        date=d,
        market="TWSE",
        foreign_net=total if foreign is None else foreign,
        trust_net=trust,
        dealer_net=0,
        total_net=total,
        margin_balance=margin,
    )


def test_summary_streak_and_factor(anon):
    days = pd.bdate_range("2026-11-02", periods=20).date
    with SessionLocal() as db:
        for i, d in enumerate(days):
            # 前 15 天賣超、最後 5 天外資連續買超；融資餘額從 10,000 張增加到 11,900 張
            total = -500_000 if i < 15 else 2_000_000
            db.add(_chip("2330", d, total, margin=10_000 + i * 100))
        db.commit()
        s = chips.summary(db, "2330")
    assert s.days == 20 and s.as_of == days[-1]
    assert s.total_lots == pytest.approx((15 * -500_000 + 5 * 2_000_000) / 1000)
    assert s.foreign_streak == 5 and s.foreign_5d_lots == 10_000
    assert s.margin_change_pct == pytest.approx(11_900 / 10_000 - 1)
    f = rating.chips_factor(s, volume_20d=100_000_000)
    assert 0 <= f.score <= 100 and any("連續 5 日買超" in d for d in f.details)
    assert rating.chips_factor(None, 1e8).score is None
    # 法人大買、融資減少 → 偏多；法人大賣、融資大增 → 偏空
    strong = chips.Summary("X", None, 20, 0, 0, 0, 8000, 0, 0, 0, 0, 1, -0.1, 0, 0)
    weak = chips.Summary("X", None, 20, 0, 0, 0, -8000, 0, 0, 0, 0, 1, 0.2, 0, 0)
    assert rating.chips_factor(strong, 1e8).score > 70 > 30 > rating.chips_factor(weak, 1e8).score


def test_top_ranking_and_api(client):
    now = datetime.now(UTC)
    with SessionLocal() as db:
        for code, name, close in (("2330", "台積電", 1000.0), ("2317", "鴻海", 200.0)):
            db.add(TwSecurity(code=code, market="TWSE", name=name, close=close, updated_at=now))
        for d in (date(2026, 12, 3), date(2026, 12, 4)):
            db.add(_chip("2330", d, 3_000_000, foreign=2_000_000))
            db.add(_chip("2317", d, -1_000_000))
        db.commit()
        dates, rows = chips.top(db, "total", "buy", days=2)
    assert dates == [date(2026, 12, 3), date(2026, 12, 4)]
    assert rows[0]["code"] == "2330" and rows[0]["lots"] == 6000 and rows[0]["amount"] == 6e9

    r = client.get("/api/tw/chips/top", params={"by": "foreign", "side": "sell"}).json()
    assert r["dates"] == ["2026-12-04"] and [x["code"] for x in r["rows"]] == ["2317"]
    assert client.get("/api/tw/chips/top", params={"by": "x"}).status_code == 422
    c = client.get("/api/tw/chips/2330.TW").json()
    assert c["code"] == "2330" and len(c["series"]) == 2 and c["series"][-1]["total_lots"] == 3000
    assert c["summary"]["foreign_lots"] == 4000
    assert client.get("/api/tw/chips/AAPL").status_code == 404


def test_portfolio_dividends(client, monkeypatch):
    from app.routers import tw

    monkeypatch.setattr(tw, "taipei_today", lambda: date(2026, 12, 7))
    import app.routers.portfolio as portfolio

    monkeypatch.setattr(portfolio, "taipei_today", lambda: date(2026, 12, 7))
    client.post(
        "/api/portfolio/holdings", json={"symbol": "2330.TW", "quantity": 2000, "avg_cost": 500}
    )
    client.post("/api/assets", json={"symbol": "0056.TW"})
    with SessionLocal() as db:
        tw_dividends.store(db, tw_dividends.parse_twse(sample("twse_dividends.json")))
        tw_dividends.store(
            db,
            [
                {
                    "code": "0056",
                    "ex_date": date(2026, 12, 18),
                    "kind": "息",
                    "name": "元大高股息",
                    "market": "TWSE",
                    "cash_dividend": None,
                    "stock_dividend": None,
                }
            ],
        )
        db.commit()
    ev = client.get("/api/portfolio/dividends").json()
    by = {e["code"]: e for e in ev}
    assert set(by) == {"2330", "0056"}  # 只列持倉與觀察清單
    assert by["2330"]["source"] == "holding" and by["2330"]["est_cash"] == pytest.approx(
        14_000, rel=1e-5
    )
    assert by["0056"]["source"] == "watchlist" and by["0056"]["est_cash"] is None
    assert by["2330"]["symbol"] == "2330.TW"
    market = client.get("/api/tw/dividends", params={"days": 30}).json()
    assert {e["code"] for e in market} >= {"2330", "00400A", "0056"}


# ---------------------------------------------------------------- 主動式 ETF 動向


def test_active_moves_aggregates_managers(client):
    now = datetime.now(UTC)
    with SessionLocal() as db:
        for code, name in (("00981A", "主動統一台股增長"), ("00403A", "主動統一升級50")):
            db.add(
                TwEtfInfo(
                    code=code,
                    symbol=f"{code}.TW",
                    market="TWSE",
                    name=name,
                    category="主動式",
                    index_name="",
                    issuer="統一投信",
                    manager="",
                    units=1e9,
                    nav=10.0,
                    dividends=[],
                    fetched_at=now,
                )
            )
        for code, close in (("2330", 1000.0), ("2454", 1500.0), ("2317", 200.0)):
            db.add(TwSecurity(code=code, market="TWSE", name=code, close=close, updated_at=now))
        db.commit()
        d1, d2 = date(2026, 12, 3), date(2026, 12, 4)
        # 兩檔單位數都不變：變化全部是經理人主動買賣
        for etf, before, after in (
            ("00981A", {"2330": 1_000_000, "2317": 500_000}, {"2330": 1_200_000, "2317": 300_000}),
            ("00403A", {"2330": 800_000, "2454": 100_000}, {"2330": 900_000}),
        ):
            for d, lines in ((d1, before), (d2, after)):
                snap = Snapshot(
                    etf, d, [Line(c, "", n) for c, n in lines.items()], "fund", 1e9, "uni"
                )
                assert holdings.store(db, snap, d2)
        assert svc.active_etf_codes(db) == ["00403A", "00981A"]
    r = client.get("/api/etf/active-moves").json()
    assert {e["code"] for e in r["etfs"]} == {"00981A", "00403A"}
    top = r["buys"][0]
    assert (
        top["code"] == "2330" and len(top["buyers"]) == 2 and top["net_lots"] == pytest.approx(300)
    )
    sells = {x["code"]: x for x in r["sells"]}
    assert sells["2454"]["sellers"][0]["status"] == "removed"
    assert sells["2317"]["net_lots"] == pytest.approx(-200)


# ---------------------------------------------------------------- 評分回測校準


def test_ic_stats_detects_predictive_factor():
    rng = np.random.default_rng(0)
    rows = []
    for w in range(40):
        for s in range(8):
            good = rng.normal()
            rows.append(
                {
                    "symbol": f"S{s}",
                    # 各商品的取樣日落在同一週的不同天（週一到週五輪替），仍算同一週
                    "date": date(2025, 1, 6) + timedelta(weeks=w, days=s % 5),
                    "trend": good,
                    "momentum": rng.normal(),  # 與報酬無關
                    "fwd_21": good * 0.05 + rng.normal(0, 0.03),
                    "fwd_63": good * 0.08 + rng.normal(0, 0.05),
                }
            )
    df = pd.DataFrame(rows)
    good = calibration.ic_stats(df, "trend", 21)
    noise = calibration.ic_stats(df, "momentum", 21)
    # 依日曆週分組：40 週（以日期分組會拆成 40 × 5 組、每組不足 5 檔而無法計算）
    assert good["ic"] > 0.5 and good["t_stat"] > 5 and good["weeks"] == 40
    assert abs(noise["ic"]) < 0.15
    assert calibration.ic_stats(df.head(4), "trend", 21)["ic"] is None  # 每週不足 5 檔


def _cal(db, factor, ic, t, weeks=52):
    for h in calibration.HORIZONS:
        db.merge(
            RatingCalibration(
                factor=factor,
                horizon=h,
                ic=ic,
                t_stat=t,
                weeks=weeks,
                samples=400,
                symbols=10,
                computed_at=datetime.now(UTC),
            )
        )


def test_calibration_adjusts_only_significant_factors(anon):
    with SessionLocal() as db:
        assert calibration.summary(db) is None
        _cal(db, "trend", 0.08, 3.1)  # 顯著正向 → 權重提高
        _cal(db, "momentum", -0.06, -2.5)  # 顯著負向 → 權重降低
        _cal(db, "risk", 0.2, 1.2)  # 不顯著 → 不調整
        _cal(db, "relative", 0.1, 4.0, weeks=10)  # 週數不足 → 不調整
        _cal(db, "score", 0.01, 0.3)
        db.commit()
        s = calibration.summary(db)
    assert s["multipliers"] == {"trend": pytest.approx(1.32), "momentum": pytest.approx(0.76)}
    pub = s["public"]
    assert pub["reliable"] is False and "僅供參考" in pub["note"]
    assert s["factor_ic"]["trend"] == 0.08

    ind = _indicators()
    base = rating.build_rating(ind, 0.0, None, [])
    tuned = rating.build_rating(ind, 0.0, None, [], calibration=s)
    w0 = {f["key"]: f["weight"] for f in base["factors"]}
    w1 = {f["key"]: f for f in tuned["factors"]}
    assert w1["trend"]["weight"] > w0["trend"] and w1["momentum"]["weight"] < w0["momentum"]
    assert w1["trend"]["multiplier"] == pytest.approx(1.32) and w1["risk"]["multiplier"] == 1.0
    assert sum(f["weight"] for f in tuned["factors"]) == pytest.approx(1, abs=1e-2)
    assert tuned["calibration"]["adjusted"] == s["multipliers"]


def _indicators():
    from app.services.analytics import indicators

    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2023-01-02", periods=500).date
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0005, 0.01, 500))), index=idx)
    df = pd.DataFrame(
        {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": 1e6},
        index=idx,
    )
    return indicators(df)


def test_score_history_includes_factor_scores():
    pts = rating.score_history(_indicators(), None, 0.0, weeks=10)
    assert pts and {"trend", "momentum", "risk"} <= set(pts[-1]["factors"])


def test_calibration_refresh_from_price_cache(anon):
    """每週的校準工作：讀取快取行情（排除模擬資料）計算各面向 IC 並寫入"""
    from app.crawler import jobs
    from app.models import Asset, PriceBar

    idx = pd.bdate_range("2024-06-03", periods=420).date
    with SessionLocal() as db:
        for i in range(6):
            a = Asset(symbol=f"S{i}", name=f"S{i}", asset_type="stock", data_source="yfinance")
            db.add(a)
            db.flush()
            rng = np.random.default_rng(i)
            close = 100 * np.exp(np.cumsum(rng.normal(0.0003 * i, 0.012, len(idx))))
            db.add_all(
                PriceBar(
                    asset_id=a.id, date=d, open=c, high=c * 1.01, low=c * 0.99, close=c, volume=1000
                )
                for d, c in zip(idx, close, strict=True)
            )
        db.add(Asset(symbol="DEMO", name="DEMO", asset_type="stock", data_source="demo"))
        db.commit()
        run = jobs.refresh_rating_calibration(db)
        assert run.status == "success" and run.items == 6  # 模擬資料不納入
        rows = {(r.factor, r.horizon): r for r in db.query(RatingCalibration)}
        assert set(rows) == {(f, h) for f in calibration.FACTORS for h in calibration.HORIZONS}
        score = rows[("score", 21)]
        assert score.weeks > 20 and score.ic is not None and score.symbols == 6
        assert rows[("industry", 63)].ic is None  # 沒有產業指數
        assert calibration.summary(db)["public"]["symbols"] == 6
