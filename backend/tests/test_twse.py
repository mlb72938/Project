"""台股 ETF 官方資料（TWSE / TPEx）：解析、合併、寫入，以及在 ETF API 中的呈現。"""

import copy
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.config import get_settings
from app.crawler import jobs, twse

# 依實際端點格式縮減的樣本（2026-11-23 取得）
NAV = {
    "a1": [
        {
            "msgArray": [
                {
                    "a": "0050",
                    "b": "元大台灣50",
                    "c": 26407000000,
                    "d": 0,
                    "e": 87.0,
                    "f": 86.58,
                    "g": 0.49,
                    "h": "84.6700",
                    "i": "20261123",
                    "j": "13:31:00",
                },
                {
                    "a": "00679B",
                    "b": "元大美債20年",
                    "c": "5784192000",
                    "d": "0",
                    "e": "26.33",
                    "f": "26.3492",
                    "g": "-0.07",
                    "h": "26.4762",
                    "i": "20261123",
                    "j": "17:00:00",
                },
                {
                    "a": "00632R",
                    "b": "元大台灣50反1",
                    "c": 2041707730,
                    "e": 12.16,
                    "f": 12.22,
                    "g": -0.49,
                    "h": "12.5100",
                    "i": "20261123",
                },
            ]
        },
        {"msgArray": []},
    ]
}
BASIC = [
    {
        "基金代號": "0050",
        "基金簡稱": "元大台灣50",
        "基金類型": "國內成分證券指數股票型基金",
        "標的指數/追蹤指數名稱": "臺灣50指數",
        "是否包含國外成分股": "否",
        "成立日期": "0920625",
        "上市日期": "0920630",
        "基金經理人": "陳重銓",
    },
    {
        "基金代號": "00632R",
        "基金簡稱": "元大台灣50反1",
        "基金類型": "槓桿/反向指數股票型基金",
        "標的指數/追蹤指數名稱": "臺灣50指數",
        "是否包含國外成分股": "否",
        "成立日期": "1011030",
        "上市日期": "1011106",
        "基金經理人": "不適用",
    },
]
PRODUCTS = {
    "status": "success",
    "data": [
        {
            "stockNo": "0050",
            "stockName": "元大台灣50",
            "listingDate": "2003.06.30",
            "indexName": "富時臺灣證券交易所臺灣50指數",
            "totalAv": "22,862",
            "holders": "4,038,137",
            "issuer": "元大證券投資信託股份有限公司",
        },
    ],
}
DIVIDENDS = {
    "fields": [
        "證券代號",
        "證券簡稱",
        "除息交易日",
        "收益分配基準日",
        "收益分配發放日",
        "收益分配金額 (每1受益權益單位)",
        "收益分配標準 (102年度起啟用)",
        "公告年度",
    ],
    "data": [
        ["0050", "元大台灣50", "115年07月21日", "115年07月27日", "115年08月10日", "0.6", "…", 115],
        ["0050", "元大台灣50", "115年01月22日", "115年01月28日", "115年02月11日", "1.0", "…", 115],
        ["0050", "元大台灣50", "113年07月16日", "113年07月22日", "113年08月05日", "1.0", "…", 113],
    ],
}


class FakeResp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


@pytest.fixture()
def fake_twse(monkeypatch):
    responses = {
        twse.URL_NAV: NAV,
        twse.URL_BASIC: BASIC,
        twse.URL_PRODUCTS: PRODUCTS,
        twse.URL_DIVIDENDS: DIVIDENDS,
    }
    calls = []

    def get(url, **kw):
        calls.append((url, kw["headers"]["User-Agent"]))
        if isinstance(responses[url], Exception):
            raise responses[url]
        return FakeResp(responses[url])

    monkeypatch.setattr(twse.httpx, "get", get)
    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    return {"responses": responses, "calls": calls}


# ---------------------------------------------------------------- 解析


def test_date_and_number_parsing():
    assert twse.roc_date("1151122") == date(2026, 11, 22)
    assert twse.roc_date("115年07月21日") == date(2026, 7, 21)
    assert twse.roc_date("0920625") == date(2003, 6, 25)
    assert twse.roc_date("") is None and twse.roc_date("不適用") is None
    assert twse.ad_date("2003.06.30") == date(2003, 6, 30)
    assert twse.number("4,038,137") == 4038137
    assert twse.short_name("國泰20年美債(基金之配息來源可能為收益平準金)") == "國泰20年美債"
    assert twse.short_name("元大台灣50反1") == "元大台灣50反1"
    assert twse.number("-") is None
    assert twse.subtype_from_category("國外成分證券指數股票型基金") == "國外"
    assert twse.subtype_from_category("國內成分證券主動式交易所交易基金(股票)") == "主動式"
    assert twse.tw_symbol("00679B") and twse.tw_symbol("0050.TW") and twse.tw_symbol("00679B.TWO")
    assert not twse.tw_symbol("2330.TW") and not twse.tw_symbol("QQQ")


def test_fetch_all_merges_sources(fake_twse):
    rows = twse.fetch_all()
    r = rows["0050"]
    assert (r["symbol"], r["market"]) == ("0050.TW", "TWSE")
    assert r["category"] == "國內成分證券指數股票型基金"
    assert r["issuer"] == "元大投信"
    assert r["holders"] == 4038137
    assert r["inception_date"] == date(2003, 6, 25) and r["has_foreign"] is False
    assert r["aum"] == pytest.approx(26407000000 * 84.67)  # 單位數 × 淨值
    assert [d["ex_date"] for d in r["dividends"]] == ["2026-07-21", "2026-01-22", "2024-07-16"]
    assert rows["00632R"]["manager"] == ""  # 「不適用」視為空值
    # 只出現在 MIS 的是上櫃 ETF
    b = rows["00679B"]
    assert (b["symbol"], b["market"]) == ("00679B.TWO", "TPEx")
    assert b["nav"] == 26.4762 and b["premium_pct"] == -0.07
    # 使用可辨識的 User-Agent
    assert {ua for _, ua in fake_twse["calls"]} == {get_settings().crawler_user_agent}


def test_optional_sources_may_fail(fake_twse):
    fake_twse["responses"][twse.URL_DIVIDENDS] = RuntimeError("timeout")
    fake_twse["responses"][twse.URL_PRODUCTS] = RuntimeError("timeout")
    rows = twse.fetch_all()
    assert rows["0050"]["dividends"] == [] and rows["0050"]["category"]
    # 淨值來源是唯一涵蓋上櫃的資料，失敗就整批失敗（保留舊資料）
    fake_twse["responses"][twse.URL_NAV] = RuntimeError("down")
    with pytest.raises(RuntimeError):
        twse.fetch_all()


def test_trailing_yield():
    info = twse.TwEtfInfo(
        price=80.0,
        dividends=[
            {"ex_date": "2026-07-21", "amount": 0.6},
            {"ex_date": "2026-01-22", "amount": 1.0},
            {"ex_date": "2024-07-16", "amount": 1.0},
        ],
    )
    total, yld = twse.trailing_yield(info, today=date(2026, 11, 24))
    assert total == pytest.approx(1.6) and yld == pytest.approx(0.02)


# ---------------------------------------------------------------- 寫入與 API


def test_crawler_job_and_etf_api(client, fake_twse, monkeypatch):
    from app.database import SessionLocal

    settings = get_settings()
    # 行情與 ETF 成分股用 demo（不連網），只有官方資料走假的 TWSE 端點
    monkeypatch.setattr(settings, "market_data_provider", "demo")
    client.post("/api/assets", json={"symbol": "0050"})
    monkeypatch.setattr(settings, "market_data_provider", "yfinance")
    with SessionLocal() as db:
        run = jobs.refresh_tw_etf_info(db)
        assert (run.status, run.items) == ("success", 3)
        assert not jobs.tw_etf_info_due(db)  # 6 小時內不重抓
    monkeypatch.setattr(settings, "market_data_provider", "demo")
    assert client.get("/api/assets/0050.TW").json()["asset_subtype"] == "國內"

    p = client.get("/api/etf/0050.TW").json()
    assert p["name"] == "元大台灣50" and p["family"] == "元大投信"
    assert p["total_assets"] == pytest.approx(26407000000 * 84.67)  # 官方規模優先
    assert p["tw"]["index_name"] == "臺灣50指數" and p["tw"]["premium_pct"] == 0.49
    assert len(p["tw"]["dividends"]) == 3


def test_tw_etf_without_holdings_is_still_comparable(client, fake_twse, monkeypatch):
    """債券 ETF 在 Yahoo 沒有成分股：有官方資料就可以查詢與比較，只輸入代號也找得到"""
    from app.crawler import etf as etf_svc
    from app.database import SessionLocal

    with SessionLocal() as db:
        twse.refresh(db)

    def no_holdings(symbol):
        raise etf_svc.NotAnEtf(symbol)

    monkeypatch.setattr(etf_svc, "fetch_profile", no_holdings)
    p = client.get("/api/etf/00679B").json()
    assert p["symbol"] == "00679B.TWO" and p["holdings"] == []
    assert p["tw"]["market"] == "TPEx" and p["tw"]["nav"] == 26.4762

    # 非台股 ETF 沒有官方資料：維持原本的 404
    assert client.get("/api/etf/NOTANETF").status_code == 404


def test_demo_mode_skips_network(client, monkeypatch):
    from app.database import SessionLocal

    monkeypatch.setattr(twse.httpx, "get", lambda *a, **k: pytest.fail("不應連網"))
    with SessionLocal() as db:
        assert twse.refresh(db) == 0


# ---------------------------------------------------------------- 名稱修正


def test_clean_name():
    assert twse.clean_name("元大S&amp;P500") == "元大S&P500"
    assert twse.clean_name("期元大S&amp;P日圓正2(原名：元大S&amp;P日圓正2)") == "期元大S&P日圓正2"
    # 更名註記裡有括號：直接截到結尾
    long = (
        "台新15年期（以上）A-BBB美元電信債券ETF基金"
        "（原名稱：新光15年期（以上）A-BBB美元電信債券ETF基金）"
    )
    assert twse.clean_name(long) == "台新15年期（以上）A-BBB美元電信債券ETF基金"
    assert twse.clean_name(
        "國泰永續高股息(基金之配息來源可能為收益平準金且並無保證收益及配息)"
    ) == ("國泰永續高股息")
    assert twse.clean_name("元大　台灣50 ") == "元大 台灣50"


def test_refresh_fixes_names_and_records_flows(client, fake_twse, monkeypatch):
    from datetime import UTC, datetime

    from app.database import SessionLocal
    from app.models import Asset, DataQualityIssue, TwEtfFlow, TwEtfInfo, TwSecurity

    settings = get_settings()
    monkeypatch.setattr(settings, "market_data_provider", "demo")
    client.post("/api/assets", json={"symbol": "0050"})
    monkeypatch.setattr(settings, "market_data_provider", "yfinance")

    nav = copy.deepcopy(NAV)
    rows = nav["a1"][0]["msgArray"]
    rows[0]["d"] = 20000000  # 0050 淨申購 20,000 張
    rows[1]["b"] = "元大美國政府20年期(以上)債券證券投資信託基金"  # MIS 給法定全名
    fake_twse["responses"][twse.URL_NAV] = nav
    basic = copy.deepcopy(BASIC)
    basic[0]["基金簡稱"] = "元大台灣50(原名：元大台灣卓越50)"
    basic[0]["基金中文名稱"] = "元大台灣卓越50證券投資信託基金"
    fake_twse["responses"][twse.URL_BASIC] = basic
    with SessionLocal() as db:
        # 交易所的交易簡稱優先
        db.add(
            TwSecurity(
                code="00679B",
                market="TPEx",
                name="元大美債20年",
                full_name="",
                industry_code="",
                updated_at=datetime.now(UTC),
            )
        )
        db.commit()
        twse.refresh(db, today=date(2026, 11, 24))
        info = db.get(TwEtfInfo, "0050")
        assert info.name == "元大台灣50" and info.full_name == "元大台灣卓越50證券投資信託基金"
        assert info.units_change == 20000000
        b = db.get(TwEtfInfo, "00679B")
        assert b.name == "元大美債20年" and b.full_name.endswith("證券投資信託基金")
        # 目錄中的台股 ETF 名稱改成官方名稱（不再是 Yahoo 的投信英文名稱）
        assert db.query(Asset).filter_by(symbol="0050.TW").one().name == "元大台灣50"
        flow = db.get(TwEtfFlow, ("0050", date(2026, 11, 23)))
        assert (flow.units_change, flow.source, flow.gap) == (20000000, "mis", False)
        assert db.get(TwEtfFlow, ("00632R", date(2026, 11, 23))).units_change is None

        # 隔一個交易日：00632R 沒有增減欄位 → 以單位數相減推得；0050 官方增減與差額不符 → warning
        rows[0].update({"c": 26407000000 + 5000000, "d": 1000000, "i": "20261124"})
        rows[2].update({"c": 2041707730 - 3000000, "i": "20261124"})
        rows[1]["i"] = "20261124"
        twse.refresh(db, today=date(2026, 11, 24))
        r = db.get(TwEtfFlow, ("00632R", date(2026, 11, 24)))
        assert (r.units_change, r.source) == (-3000000, "diff")
        rules = {(i.subject, i.rule) for i in db.query(DataQualityIssue)}
        assert ("0050", "units_change_mismatch") in rules

    f = client.get("/api/etf/0050/flows").json()
    assert [p["lots_change"] for p in f["points"]] == [20000, 1000]
    assert f["lots_5d"] == 21000 and f["units_lots"] == pytest.approx(26412000)
    top = client.get("/api/etf/flows/top?side=redeem").json()
    assert top[0]["code"] == "00632R" and top[0]["lots_change"] == -3000
    assert client.get("/api/etf/flows/top?side=create").json()[0]["code"] == "0050"


def test_yesterdays_flow_is_not_stored_as_todays(client, fake_twse):
    """盤中 MIS 的日期已是今天，單位數與增減還是前一天的：先不記錄，收盤後再寫入"""
    from app.database import SessionLocal
    from app.models import DataQualityIssue, TwEtfFlow, TwEtfInfo

    nav = copy.deepcopy(NAV)
    row = nav["a1"][0]["msgArray"][0]
    fake_twse["responses"][twse.URL_NAV] = nav
    units, change = row["c"], 109_000_000
    mon, tue = date(2026, 11, 23), date(2026, 11, 24)

    def run(day: date, hour: int, **values):
        row.update({"i": day.strftime("%Y%m%d"), **values})
        at = datetime(day.year, day.month, day.day, hour, tzinfo=ZoneInfo("Asia/Taipei"))
        twse.refresh(db, today=day, now=at)
        return db.get(TwEtfFlow, ("0050", day)), db.get(TwEtfInfo, "0050")

    with SessionLocal() as db:
        flow, info = run(mon, 20, c=units, d=change)
        assert flow.units_change == change
        flow, info = run(tue, 12)  # 內容和週一完全相同
        assert flow is None and info.units_change is None
        assert db.query(DataQualityIssue).filter_by(rule="units_change_mismatch").count() == 0
        # 盤中已經更新的照常記錄
        flow, info = run(tue, 13, c=units + 2_000_000, d=2_000_000)
        assert flow.units_change == info.units_change == 2_000_000

    with SessionLocal() as db:
        # 收盤後仍然相同：就是當天的正式資料
        flow, _ = run(date(2026, 11, 25), 18)
        assert flow.units_change == 2_000_000


def test_due_after_close_checkpoints(anon):
    from datetime import UTC, datetime

    from app.database import SessionLocal
    from app.models import CrawlRun

    with SessionLocal() as db:
        # 週五 16:00（台北）成功跑過一次
        db.add(
            CrawlRun(
                job="tw_etf_info",
                status="success",
                started_at=datetime(2026, 12, 4, 8, 0, tzinfo=UTC),
            )
        )
        db.commit()
        at = lambda h, m, d=4: datetime(2026, 12, d, h, m, tzinfo=UTC)  # noqa: E731
        due = lambda now: jobs.due(db, "tw_etf_info", 6, now=now, after_close=True)  # noqa: E731
        assert not due(at(9, 20))  # 17:20：還沒到收盤後更新時點
        assert due(at(9, 40))  # 17:40：過了 17:30
        assert due(at(14, 1))  # 超過 6 小時
        assert jobs.due(db, "never_ran", 6)
        # 每週的工作不套用收盤後更新時點（以前回測每天跑兩次）
        assert not jobs.due(db, "tw_etf_info", 24 * 7, now=at(9, 40))
