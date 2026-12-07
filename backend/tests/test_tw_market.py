"""台股上市櫃證券（交易簡稱、收盤價、產業別）與產業類股指數的解析、寫入與回補。"""

from datetime import date

import pytest

from app.config import get_settings
from app.crawler import tw_market
from app.database import SessionLocal
from app.models import TwIndustryIndex, TwSecurity

QUOTES_L = [
    {"Date": "1151204", "Code": "2330", "Name": "台積電", "ClosingPrice": "2260.00"},
    {"Date": "1151204", "Code": "00646", "Name": "元大S&amp;P500", "ClosingPrice": "66.1"},
    {"Date": "1151204", "Code": "01001T", "Name": "受益證券", "ClosingPrice": "10"},
]
QUOTES_O = [
    {"Date": "1151204", "SecuritiesCompanyCode": "3105", "CompanyName": "穩懋", "Close": "584.00"},
    {
        "Date": "1151204",
        "SecuritiesCompanyCode": "00980B",
        "CompanyName": "台新特選IG債10+",
        "Close": "9.9",
    },
    {"Date": "1151204", "SecuritiesCompanyCode": "700019", "CompanyName": "權證", "Close": "1"},
]
COMPANIES_L = [{"公司代號": "2330", "公司名稱": "台灣積體電路製造股份有限公司", "產業別": "24"}]
COMPANIES_O = [
    {"SecuritiesCompanyCode": "3105", "CompanyName": "穩懋半導體", "SecuritiesIndustryCode": "24"}
]
LATEST = [
    {"日期": "1151204", "指數": "發行量加權股價指數", "收盤指數": "40963.46"},
    {"日期": "1151204", "指數": "半導體類指數", "收盤指數": "1408.71"},
    {"日期": "1151204", "指數": "電子類兩倍槓桿指數", "收盤指數": "99"},
    {"日期": "1151204", "指數": "寶島股價指數", "收盤指數": "45101.17"},
]


def history(close: float):
    return {
        "stat": "OK",
        "tables": [
            {
                "fields": ["指數", "收盤指數", "漲跌(+/-)"],
                "data": [
                    ["發行量加權股價指數", f"{close * 30:,.2f}", "+"],
                    ["半導體類指數", f"{close:,.2f}", "+"],
                ],
            }
        ],
    }


@pytest.fixture()
def fake_http(monkeypatch):
    calls = []
    responses = {
        tw_market.URL_TWSE_QUOTES: QUOTES_L,
        tw_market.URL_TPEX_QUOTES: QUOTES_O,
        tw_market.URL_TWSE_COMPANIES: COMPANIES_L,
        tw_market.URL_TPEX_COMPANIES: COMPANIES_O,
        tw_market.URL_INDEX_LATEST: LATEST,
    }

    def get_json(url, interval=1.0, **kw):
        calls.append((url, kw.get("params")))
        if url == tw_market.URL_INDEX_HISTORY:
            d = kw["params"]["date"]
            return {"stat": "很抱歉，沒有符合條件的資料!"} if d == "20261203" else history(1400)
        r = responses[url]
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(tw_market.http, "get_json", get_json)
    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    return {"calls": calls, "responses": responses}


def test_securities(anon, fake_http):
    rows = tw_market.fetch_securities()
    assert set(rows) == {"2330", "00646", "3105", "00980B"}  # 排除受益證券與權證
    assert rows["00646"]["name"] == "元大S&P500" and rows["00980B"]["market"] == "TPEx"
    assert rows["2330"]["industry_code"] == "24" and rows["2330"]["close"] == 2260
    assert rows["3105"]["quote_date"] == date(2026, 12, 4)
    with SessionLocal() as db:
        assert tw_market.refresh_securities(db) == 4
        # 產業別來源暫時失敗：保留舊值
        fake_http["responses"][tw_market.URL_TWSE_COMPANIES] = RuntimeError("timeout")
        tw_market.refresh_securities(db)
        assert db.get(TwSecurity, "2330").industry_code == "24"


def test_industry_index_latest_and_backfill(anon, fake_http):
    with SessionLocal() as db:
        n = tw_market.refresh_industry_indices(db, max_backfill=3, today=date(2026, 12, 6))
        # 最新一天 + 回補：12/4 已有，往前查 12/3（休市標記）、12/2、12/1
        assert n == 3
        names = {r.name for r in db.query(TwIndustryIndex).filter_by(date=date(2026, 12, 4))}
        assert names == {"發行量加權股價指數", "半導體類指數"}  # 不含槓桿與其他指數
        assert db.get(TwIndustryIndex, (tw_market.CLOSED, date(2026, 12, 3))) is not None
        queried = [p["date"] for u, p in fake_http["calls"] if u == tw_market.URL_INDEX_HISTORY]
        assert queried == ["20261203", "20261202", "20261201"]
        # 再跑一次：已查過（含休市日）的日期不再重複查詢
        fake_http["calls"].clear()
        tw_market.refresh_industry_indices(db, max_backfill=1, today=date(2026, 12, 6))
        assert [p["date"] for u, p in fake_http["calls"] if u == tw_market.URL_INDEX_HISTORY] == [
            "20261130"
        ]
        assert tw_market.latest_index_date(db) == date(2026, 12, 4)
        # 回補範圍約 2 年：還有很多天沒查過，爬蟲每輪都會繼續回補
        left = tw_market.missing_days(db, date(2026, 12, 6))
        assert left[0] == date(2026, 11, 27) and len(left) > 450
        assert [c for _, c in tw_market.index_series(db, "半導體類指數")][-1] == 1408.71
