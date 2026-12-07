"""台股 ETF 持股張數：投信轉接器解析、驗證後寫入、張數變化拆解（主動／被動）與 API。"""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from app.crawler import holdings
from app.crawler.holdings import adapters
from app.crawler.holdings.base import Line, Snapshot, table_after_heading
from app.database import SessionLocal
from app.models import DataQualityIssue, TwEtfInfo, TwSecurity
from app.services import holdings as svc

SAMPLES = Path(__file__).parent / "samples"  # 依 2026-12-04 實際回應縮減


def sample(name: str):
    text = (SAMPLES / name).read_text(encoding="utf-8")
    return json.loads(text) if name.endswith(".json") else text


# ---------------------------------------------------------------- 轉接器解析


def test_yuanta_uses_full_fund_shares():
    s = adapters.Yuanta().parse("0050", sample("yuanta_0050.json"))
    assert (s.as_of, s.basis, s.total_units) == (date(2026, 12, 4), "fund", 26576500000)
    lines = {x.code: x for x in s.lines}
    assert lines["2330"].shares == 675555551  # 全基金持股，不是每個申購基數的股數
    assert lines["TX 202612"].kind == "future" and lines["TX 202612"].shares == 448


def test_yuanta_pcf_fallback_scales_basket_to_fund():
    payload = sample("yuanta_0050.json")
    payload["FundWeights"] = {}
    s = adapters.Yuanta().parse("0050", payload)
    tsmc = next(x for x in s.lines if x.code == "2330")
    assert s.basis == "pcf"
    assert tsmc.shares == 12719 * 26576500000 // 500000  # 每基數股數 × 流通單位數 ÷ 基數單位數


def test_yuanta_bonds_and_foreign_stocks():
    bond = adapters.Yuanta().parse("00679B", sample("yuanta_00679B.json"))
    assert {x.kind for x in bond.lines} == {"bond"} and bond.lines[0].shares == 286300000
    foreign = adapters.Yuanta().parse("00646", sample("yuanta_00646.json"))
    assert foreign.lines[0].code == "AAPL UQ"
    assert svc.symbol_of("AAPL UQ", None) == "AAPL"


def test_other_issuers():
    uni = adapters.UniPresident().parse("00981A", sample("uni_00981A.html"))
    assert uni.as_of == date(2026, 12, 4) and uni.total_units == 12346709000
    assert next(x for x in uni.lines if x.code == "2330").shares == 20216000
    assert next(x for x in uni.lines if x.kind == "future").code == "TX 202612"

    cap = adapters.Capital().parse("00982A", sample("capital_00982A.json")["data"])
    assert cap.as_of == date(2026, 12, 4) and cap.lines[0].code == "3105"

    fubon = adapters.Fubon().parse("006208", sample("fubon_006208.html"))
    assert [x.code for x in fubon.lines] == ["2330", "2454", "2317"]  # 跳過標題列、合計列與期貨表
    assert fubon.lines[0].shares == 112603064

    kgi = adapters.Kgi().parse("009816", sample("kgi_009816.html"))
    assert kgi.total_units == 15726344000 and kgi.lines[0].shares == 42266000

    # 永豐：只取電腦版表格（手機版每檔一個表格，不重複計入），流通單位數取自基金資產表
    sp = adapters.Sinopac().parse("00888", sample("sinopac_00888.html"))
    assert sp.as_of.isoformat() == "2026-12-04" and sp.total_units == 778978000
    assert [x.code for x in sp.lines] == ["2330", "2303", "3711", "3045", "2891"]
    assert sp.lines[0].name == "台積電" and sp.lines[0].shares == 3152733
    # 網站對不存在的代號回傳清單第一檔：代號不符時不採用
    assert adapters.Sinopac().parse("00930", sample("sinopac_00888.html")) is None


def test_table_after_heading_handles_entities():
    page = "<h4>&#x80A1;&#x7968;</h4><table><tr><th>代號</th></tr><tr><td> 2330 </td></tr></table>"
    assert table_after_heading(page, "股票") == [["代號"], ["2330"]]
    assert table_after_heading(page, "債券") is None


def test_adapter_registry():
    assert isinstance(adapters.adapter_for("0050", "元大投信", "元大台灣50"), adapters.Yuanta)
    # 上櫃 ETF 沒有投信欄位：依名稱前綴判斷
    assert isinstance(adapters.adapter_for("00679B", "", "元大美債20年"), adapters.Yuanta)
    assert isinstance(
        adapters.adapter_for("00981A", "統一投信", "主動統一台股增長"), adapters.UniPresident
    )
    assert adapters.adapter_for("00878", "國泰投信", "國泰永續高股息") is None
    assert "拒絕" in adapters.unsupported_reason("國泰投信", "國泰永續高股息")
    assert isinstance(adapters.adapter_for("00888", "永豐投信", "永豐台灣ESG"), adapters.Sinopac)
    assert "防護" in adapters.unsupported_reason("中國信託投信", "中信關鍵半導體")
    assert adapters.adapter_for("00999", "凱基投信", "凱基某ETF") is None  # 凱基只支援已知代碼


# ---------------------------------------------------------------- 寫入、驗證與變化拆解


@pytest.fixture()
def tw_db(anon):
    with SessionLocal() as db:
        now = datetime.now(UTC)
        db.add(
            TwEtfInfo(
                code="00981A",
                symbol="00981A.TW",
                market="TWSE",
                name="主動統一台股增長",
                category="國內成分證券主動式交易所交易基金(股票)",
                index_name="",
                issuer="統一投信",
                manager="",
                units=10_000_000_000,
                nav=10.0,
                dividends=[],
                fetched_at=now,
            )
        )
        for code, name, ind, close in (
            ("2330", "台積電", "24", 1000.0),
            ("2454", "聯發科", "24", 1500.0),
            ("2317", "鴻海", "31", 200.0),
            ("3105", "穩懋", "24", 500.0),
        ):
            db.add(
                TwSecurity(
                    code=code,
                    market="TPEx" if code == "3105" else "TWSE",
                    name=name,
                    full_name="",
                    industry_code=ind,
                    close=close,
                    updated_at=now,
                )
            )
        db.commit()
        yield db


def _snap(as_of: date, shares: dict[str, int], units: float) -> Snapshot:
    return Snapshot(
        "00981A", as_of, [Line(c, "", n) for c, n in shares.items()], "fund", units, "uni"
    )


DAY1 = {"2330": 20_000_000, "2454": 6_000_000, "2317": 4_000_000}
# 單位數增加 10%：2330 被動 +2,000,000、主動 +500,000；2454 只有被動增減；2317 出清；3105 新增
DAY2 = {"2330": 22_500_000, "2454": 6_600_000, "3105": 1_000_000}


def test_change_split_into_creation_and_manager_trades(tw_db):
    assert holdings.store(tw_db, _snap(date(2026, 12, 3), DAY1, 10e9), date(2026, 12, 4))
    assert holdings.store(tw_db, _snap(date(2026, 12, 4), DAY2, 11e9), date(2026, 12, 4))
    v = svc.view(tw_db, "00981A", 1)
    assert (v["as_of"], v["base_as_of"]) == (date(2026, 12, 4), date(2026, 12, 3))
    assert v["units_ratio"] == pytest.approx(1.1)
    rows = {r["code"]: r for r in v["rows"]}
    tsmc = rows["2330"]
    assert tsmc["lots"] == 22500 and tsmc["change_lots"] == 2500
    assert tsmc["passive_lots"] == pytest.approx(2000) and tsmc["active_lots"] == pytest.approx(500)
    assert tsmc["status"] == "increased" and tsmc["symbol"] == "2330.TW"
    assert rows["2454"]["status"] == "unchanged"  # 只是申購帶來的增加
    assert rows["2317"]["status"] == "removed" and rows["2317"]["shares"] == 0
    assert rows["3105"]["status"] == "new" and rows["3105"]["symbol"] == "3105.TWO"
    # 權重 = 股數 × 收盤價 ÷ 基金規模（110 億單位 × 淨值 10 元）；其餘是現金等非股票部位
    assert v["aum"] == pytest.approx(110e9)
    assert tsmc["weight"] == pytest.approx(22_500_000 * 1000 / 110e9)
    stocks = 22_500_000 * 1000 + 6_600_000 * 1500 + 1_000_000 * 500
    assert sum(r["weight"] or 0 for r in v["rows"]) == pytest.approx(stocks / 110e9)
    # 產業配置變化以相同收盤價計算（鴻海出清 → 其他電子業權重歸零）
    ind = {r["label"]: r for r in v["industries"]}
    assert ind["半導體業"]["weight"] == pytest.approx(1)
    assert ind["其他電子業"]["change"] == pytest.approx(-ind["其他電子業"]["prev_weight"])
    eff, as_of = svc.effective_holdings(tw_db, "00981A")
    assert as_of == date(2026, 12, 4) and eff[0]["symbol"] == "2330.TW" and eff[0]["lots"] == 22500


def test_parser_breakage_is_rejected_and_old_data_kept(tw_db):
    many = {f"{1000 + i}": 1000 for i in range(20)}
    assert holdings.store(tw_db, _snap(date(2026, 12, 3), many, 10e9), date(2026, 12, 4))
    few = {"1000": 1000, "1001": 1000}
    assert not holdings.store(tw_db, _snap(date(2026, 12, 4), few, 10e9), date(2026, 12, 4))
    assert svc.view(tw_db, "00981A", 1)["as_of"] == date(2026, 12, 3)
    issue = tw_db.query(DataQualityIssue).one()
    assert (issue.rule, issue.severity, issue.subject) == ("count_drop", "error", "00981A")


def test_unit_mistakes_are_caught_by_coverage(tw_db):
    # 規模 = 100 億單位 × 10 元 = 1,000 億
    # 誤把每個申購基數的股數當成全基金 → 市值只有規模的萬分之一
    basket = {"2330": 2_000, "2454": 600}
    assert not holdings.store(tw_db, _snap(date(2026, 12, 4), basket, 10e9), date(2026, 12, 4))
    assert tw_db.query(DataQualityIssue).one().rule == "coverage_low"


# ---------------------------------------------------------------- API


def test_holdings_api_and_holders(client, tw_db):
    holdings.store(tw_db, _snap(date(2026, 12, 3), DAY1, 10e9), date(2026, 12, 4))
    holdings.store(tw_db, _snap(date(2026, 12, 4), DAY2, 11e9), date(2026, 12, 4))
    r = client.get("/api/etf/00981A/holdings").json()
    assert r["supported"] and r["as_of"] == "2026-12-04" and r["source"] == "uni"
    tsmc = next(x for x in r["rows"] if x["code"] == "2330")
    assert (tsmc["lots"], tsmc["active_lots"], tsmc["unit"]) == (22500, pytest.approx(500), "張")

    h = client.get("/api/etf/holders/2330.TW").json()
    assert h[0]["etf"] == "00981A.TW" and h[0]["lots"] == 22500 and h[0]["source"] == "issuer"
    assert h[0]["name"] == "主動統一台股增長"

    tw_db.add(
        TwEtfInfo(
            code="00878",
            symbol="00878.TW",
            market="TWSE",
            name="國泰永續高股息",
            category="",
            index_name="",
            issuer="國泰投信",
            manager="",
            dividends=[],
            fetched_at=datetime.now(UTC),
        )
    )
    tw_db.commit()
    r = client.get("/api/etf/00878/holdings").json()
    assert not r["supported"] and "國泰" in r["note"] and r["rows"] == []
    assert client.get("/api/etf/SPY/holdings").status_code == 404


def test_compare_and_profile_use_issuer_holdings(client, tw_db):
    holdings.store(tw_db, _snap(date(2026, 12, 4), DAY1, 10e9), date(2026, 12, 4))
    p = client.get("/api/etf/00981A").json()
    assert p["holdings_source"] == "issuer" and p["holdings_as_of"] == "2026-12-04"
    assert p["holdings"][0] == {
        "symbol": "2330.TW",
        "name": "台積電",
        "weight": pytest.approx(20e6 * 1000 / 100e9, abs=1e-6),  # 規模 = 100 億單位 × 10 元
        "shares": 20_000_000,
        "lots": 20000,
    }
    assert p["top10_weight"] == pytest.approx((20e6 * 1000 + 6e6 * 1500 + 4e6 * 200) / 100e9)


def test_ensure_fresh_fetches_missing_or_stale_holdings_once(tw_db, monkeypatch):
    """不在觀察清單的 ETF：沒有快照或太舊時當場抓；失敗後一小時內不重抓"""
    from app.config import get_settings

    calls = []
    monkeypatch.setattr(get_settings(), "market_data_provider", "yfinance")
    monkeypatch.setattr(
        holdings, "refresh_one", lambda db, code, today=None: calls.append(code) or False
    )
    holdings._attempts.clear()
    holdings.ensure_fresh(tw_db, "00981A")  # 沒有快照 → 抓
    holdings.ensure_fresh(tw_db, "00981A")  # 剛抓過沒資料 → 不重試
    assert calls == ["00981A"]
    holdings._attempts.clear()
    today = date.today()
    assert holdings.store(tw_db, _snap(today, DAY1, 10e9), today)
    holdings.ensure_fresh(tw_db, "00981A")  # 快照夠新 → 不抓
    holdings.ensure_fresh(tw_db, "00878")  # 沒有官方資料、不支援 → 不抓
    assert calls == ["00981A"]


def test_compare_lists_every_holding_with_lots(client, tw_db):
    """兩檔都有投信完整持股：成分股對照列出全部成分股（不只前十五大）與各檔張數"""
    now = datetime.now(UTC)
    extra = {f"{1101 + i}": 1_000_000 for i in range(20)}
    for code in extra:
        tw_db.add(
            TwSecurity(
                code=code,
                market="TWSE",
                name=code,
                full_name="",
                industry_code="01",
                close=10.0,
                updated_at=now,
            )
        )
    tw_db.add(
        TwEtfInfo(
            code="0050",
            symbol="0050.TW",
            market="TWSE",
            name="元大台灣50",
            category="",
            index_name="",
            issuer="元大投信",
            manager="",
            units=1e9,
            nav=100.0,
            dividends=[],
            fetched_at=now,
        )
    )
    tw_db.commit()
    today = date(2026, 12, 4)
    holdings.store(tw_db, _snap(today, {**DAY1, **extra}, 10e9), today)
    s = Snapshot(
        "0050",
        today,
        [Line("2330", "", 50_000_000), Line("2454", "", 3_000_000)],
        "fund",
        1e9,
        "yuanta",
    )
    holdings.store(tw_db, s, today)

    r = client.post("/api/etf/compare", json={"symbols": ["00981A", "0050"], "period": "1y"}).json()
    assert {p["holdings_source"] for p in r["profiles"]} == {"issuer"}
    assert len(r["holdings"]) == 23  # 00981A 的 23 檔全部列出
    tsmc = r["holdings"][0]
    assert tsmc["symbol"] == "2330.TW" and tsmc["count"] == 2
    assert tsmc["lots"] == {"00981A.TW": 20000, "0050.TW": 50000}
    assert r["common"]["00981A.TW"]["0050.TW"] == 2 and r["common"]["0050.TW"]["0050.TW"] == 2
