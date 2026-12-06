"""評分依產業調整：產業門檻、產業趨勢面向、產業判斷。"""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.database import SessionLocal
from app.models import Asset, MarketIndicator, TwIndustryIndex, TwSecurity
from app.services import rating, sector

BANK = {
    "returnOnEquity": 0.12,
    "profitMargins": 0.30,
    "revenueGrowth": 0.05,
    "debtToEquity": 900,  # 銀行的負債是存款，數字天生很高
    "currentRatio": 0.3,
}


def test_financials_ignore_leverage_metrics():
    default = rating.fundamental_factor(BANK)
    bank = rating.fundamental_factor(BANK, sector.profile("financials"), "金融保險")
    assert bank.score > default.score + 15
    assert not any(d.startswith(("負債權益比", "流動比率")) for d in bank.details)
    assert "依「金融保險」產業門檻評分" in bank.details


def test_valuation_threshold_by_sector():
    exp = {"forwardPE": 45, "trailingPE": 50}
    assert any("較貴" in d for d in rating.valuation_factor(exp, 100).details)
    assert not any(
        "較貴" in d for d in rating.valuation_factor(exp, 100, sector.profile("technology")).details
    )


def test_profiles_are_complete():
    for key, p in sector.SECTOR_PROFILES.items():
        assert key in sector.SECTOR_LABEL
        for band in (p.roe, p.margin, p.revenue_growth, p.earnings_growth, p.current_ratio):
            assert band is None or band[0] < band[1]
        assert p.debt_to_equity is None or p.debt_to_equity[0] > p.debt_to_equity[1]


def _trend(rel_1m, rel_3m):
    return sector.Trend(
        "半導體類指數", "半導體業", 0.02 + rel_1m, 0.04 + rel_3m, 0.02, 0.04, "加權指數"
    )


def test_industry_factor():
    assert rating.industry_factor(None).score is None
    strong = rating.industry_factor([(1.0, _trend(0.05, 0.10))])
    weak = rating.industry_factor([(1.0, _trend(-0.05, -0.10))])
    flat = rating.industry_factor([(1.0, _trend(0, 0))])
    assert strong.score > 85 and weak.score < 15 and flat.score == pytest.approx(50)
    assert strong.comment == "產業強於大盤" and "半導體類指數" in strong.details[0]
    # ETF：依產業曝險加權
    mix = rating.industry_factor([(0.75, _trend(0.06, 0.12)), (0.25, _trend(-0.06, -0.12))])
    assert mix.score == pytest.approx(75) and "（占 75%）" in mix.details[0]


def _series(db, name, start, step, n=70):
    d = date(2026, 8, 1)
    for i in range(n):
        db.add(TwIndustryIndex(name=name, date=d + timedelta(days=i), close=start + step * i))


def test_classify_and_trends(anon):
    now = datetime.now(UTC)
    with SessionLocal() as db:
        for code, ind in (("2881", "17"), ("2412", "27"), ("2330", "24")):
            db.add(
                TwSecurity(
                    code=code,
                    market="TWSE",
                    name=code,
                    full_name="",
                    industry_code=ind,
                    updated_at=now,
                )
            )
        _series(db, "半導體類指數", 1000, 10)  # 漲得比大盤快
        _series(db, "發行量加權股價指數", 20000, 20)
        for sym, c1, c3 in (("SMH", 0.08, 0.15), ("^GSPC", 0.02, 0.05)):
            db.add(
                MarketIndicator(
                    symbol=sym,
                    name=sym,
                    category="sector",
                    last=1,
                    change_1m=c1,
                    change_3m=c3,
                    updated_at=now,
                )
            )
        db.commit()

        bank = Asset(symbol="2881.TW", asset_type="stock")
        assert sector.classify(db, bank, None).key == "financials" and bank.sector == "financials"
        assert sector.classify(db, Asset(symbol="2412.TW"), None).key == "communication"  # 電信

        tsmc = Asset(symbol="2330.TW", asset_type="stock")
        info = sector.classify(db, tsmc, None)
        assert (info.key, info.label, info.source) == ("technology", "半導體業", "twse")
        ((w, t),) = sector.trends_for(db, tsmc, info)
        assert t.name == "半導體類指數" and t.ret_3m > t.market_3m

        nvda = Asset(symbol="NVDA", asset_type="stock")
        info = sector.classify(db, nvda, {"sector": "Technology", "industry": "Semiconductors"})
        ((w, t),) = sector.trends_for(db, nvda, info)
        assert t.name == "SMH" and t.benchmark == "S&P 500"
        # 沒有資料來源時沿用上次的判斷
        assert sector.classify(db, nvda, None).source == "cache"


def test_rating_api_applies_sector(client):
    now = datetime.now(UTC)
    client.post("/api/assets", json={"symbol": "2330"})
    with SessionLocal() as db:
        db.add(
            TwSecurity(
                code="2330",
                market="TWSE",
                name="台積電",
                full_name="",
                industry_code="24",
                updated_at=now,
            )
        )
        _series(db, "半導體類指數", 1000, 10)
        _series(db, "發行量加權股價指數", 20000, 20)
        db.commit()
    r = client.get("/api/analysis/2330.TW/rating").json()
    assert r["sector"] == {
        "key": "technology",
        "label": "半導體業",
        "profile": "科技",
        "source": "twse",
    }
    ind = next(f for f in r["factors"] if f["key"] == "industry")
    assert ind["score"] > 60 and ind["weight"] > 0
