"""真實資料來源的契約測試：確認 TWSE / TPEx / 各投信的格式沒有變，抓到的資料能通過驗證。

不在一般 CI 執行（會連線到外部網站）；由 .github/workflows/live-sources.yml 每個交易日晚上執行，
本機可用 `RUN_LIVE=1 uv run pytest -m live -v` 手動跑。請求都經過 app/crawler/http.py 的間隔限制。
"""

import os
from datetime import UTC, date, datetime

import pytest

from app.config import get_settings
from app.crawler import holdings, http, tw_market, twse, validate
from app.crawler.holdings import adapters
from app.database import SessionLocal
from app.models import Asset, DataQualityIssue, TwEtfInfo
from app.services import holdings as svc

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("RUN_LIVE") != "1", reason="需 RUN_LIVE=1（連線到真實資料來源）"
    ),
]

TODAY = datetime.now(UTC).date()
ISSUERS = [
    ("0050", adapters.Yuanta),
    ("00981A", adapters.UniPresident),
    ("00982A", adapters.Capital),
    ("006208", adapters.Fubon),
    ("009816", adapters.Kgi),
]


@pytest.fixture(scope="module")
def real_mode():
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(get_settings(), "market_data_provider", "yfinance")
        yield


@pytest.fixture(scope="module")
def etf_rows(real_mode):
    return twse.fetch_all()


@pytest.fixture(scope="module")
def securities(real_mode):
    return tw_market.fetch_securities()


def test_mis_has_units_change(etf_rows):
    assert len(etf_rows) > 300
    assert sum(1 for r in etf_rows.values() if r.get("units_change")) > 10  # 每天都有 ETF 申贖
    assert all(
        r["units"] and r["units"] > 0 for r in etf_rows.values() if r.get("units") is not None
    )
    issues = [
        i for c, r in etf_rows.items() for i in validate.check_name("live", c, r.get("name", ""))
    ]
    assert not [i for i in issues if i.rule == "name_not_clean"], issues[:5]


def test_securities_names_and_industries(securities):
    assert securities["2330"]["industry_code"] == "24" and securities["2330"]["close"] > 0
    assert securities["00980B"]["market"] == "TPEx"
    assert len(securities["00980B"]["name"]) <= 12  # 交易簡稱，不是法定全名
    assert "&amp;" not in securities["00646"]["name"]


def test_industry_index_latest(real_mode):
    day, closes = tw_market._parse_latest(http.get_json(tw_market.URL_INDEX_LATEST))
    assert tw_market.MARKET_INDEX in closes and "半導體類指數" in closes
    assert (TODAY - day).days <= 7


@pytest.mark.parametrize("code,cls", ISSUERS, ids=[c for c, _ in ISSUERS])
def test_issuer_holdings(code, cls, real_mode, etf_rows, securities):
    snap = cls().fetch(code, TODAY)
    assert snap is not None and snap.code == code
    stocks = [x for x in snap.lines if x.kind == "stock"]
    assert len(stocks) >= 10 and (TODAY - snap.as_of).days <= 7
    info = etf_rows[code]
    units = snap.total_units or info["units"]
    value = sum(
        x.shares * securities[x.code]["close"]
        for x in stocks
        if securities.get(x.code, {}).get("close")
    )
    issues = validate.check_holdings(
        code,
        snap.as_of,
        [{"code": x.code, "kind": x.kind, "shares": x.shares} for x in snap.lines],
        None,
        units * info["nav"],
        value,
        False,
        TODAY,
    )
    assert not validate.has_errors(issues), issues


def test_full_pipeline(anon, real_mode):
    """實際跑一輪：證券 → ETF 官方資料與申贖 → 持股張數，不應出現 error，名稱應為交易簡稱"""
    with SessionLocal() as db:
        db.add(Asset(symbol="0050.TW", name="YUANTA SECURITIES INV TRUST CO", asset_type="etf"))
        db.commit()
        assert tw_market.refresh_securities(db) > 1000
        assert twse.refresh(db) > 300
        assert holdings.refresh(db, [c for c, _ in ISSUERS]) == len(ISSUERS)
        errors = db.query(DataQualityIssue).filter_by(severity="error").all()
        assert not errors, [(e.subject, e.rule, e.message) for e in errors]
        assert db.query(Asset).filter_by(symbol="0050.TW").one().name == "元大台灣50"
        assert db.get(TwEtfInfo, "00646").name == "元大S&P500"
        v = svc.view(db, "0050", 1)
        assert v["rows"][0]["code"] == "2330" and v["rows"][0]["lots"] > 100_000
        assert 0.9 < sum(r["weight"] or 0 for r in v["rows"]) <= 1  # 0050 幾乎全是股票
        assert date.today() >= v["as_of"]
