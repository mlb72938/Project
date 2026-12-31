"""爬蟲資料驗證規則、驗證結果的保存，以及 /metrics 與系統狀態頁的輸出。"""

from datetime import date

from app.crawler import validate
from app.database import SessionLocal

TODAY = date(2026, 12, 4)


def rules(issues):
    return {(i.rule, i.severity) for i in issues}


def test_tw_etf_rules():
    ok = {
        "name": "元大台灣50",
        "units": 26e9,
        "units_change": 0,
        "premium_pct": 0.5,
        "quote_date": TODAY,
    }
    assert validate.check_tw_etf("0050", ok, 26e9, False, TODAY) == []
    bad = {**ok, "units": 0}
    assert ("units_invalid", "error") in rules(
        validate.check_tw_etf("0050", bad, None, False, TODAY)
    )
    odd = {
        **ok,
        "name": "元大S&amp;P500",
        "units_change": 1500,
        "premium_pct": 7.2,
        "quote_date": date(2026, 11, 1),
    }
    got = rules(validate.check_tw_etf("00646", odd, 26e9 - 5000, False, TODAY))
    assert got == {
        ("name_not_clean", "warning"),
        ("units_change_not_lot", "warning"),
        ("units_change_mismatch", "warning"),
        ("premium_extreme", "warning"),
        ("stale", "warning"),
    }
    # 中間有漏抓的營業日：不比對差額
    assert ("units_change_mismatch", "warning") not in rules(
        validate.check_tw_etf("0050", {**ok, "units_change": 1000}, 26e9 - 5000, True, TODAY)
    )


def test_units_change_published_a_day_late():
    """海外、債券 ETF 的官方增減晚一天：等於前一天的單位數變化時不警告"""
    row = {"name": "元大S&P500", "units": 654_485_000, "units_change": 1_000_000}
    row["quote_date"] = TODAY
    check = lambda diff: rules(  # noqa: E731
        validate.check_tw_etf("00646", row, 654_485_000, False, TODAY, diff)
    )
    assert check(1_000_000) == set()
    mismatch = {("units_change_mismatch", "warning")}
    assert check(500_000) == mismatch and check(None) == mismatch


def test_repeated_warnings_are_recorded_once_a_day(anon):
    from datetime import UTC, datetime, timedelta

    from app.models import DataQualityIssue

    warn = validate.Issue("tw_etf_info", "stale", validate.WARNING, "0050", "舊")
    err = validate.Issue("tw_etf_info", "units_invalid", validate.ERROR, "0050", "0")
    other = validate.Issue("tw_etf_info", "stale", validate.WARNING, "0056", "舊")

    def count(db, rule, subject="0050"):
        return db.query(DataQualityIssue).filter_by(rule=rule, subject=subject).count()

    with SessionLocal() as db:
        for _ in range(3):
            validate.record(db, [warn, warn, err])
            db.commit()
        assert count(db, "stale") == 1
        assert count(db, "units_invalid") == 3  # error 每次都記，告警依近 24 小時的筆數判斷
        validate.record(db, [other])
        db.query(DataQualityIssue).filter_by(rule="stale", subject="0050").update(
            {"created_at": datetime.now(UTC) - timedelta(hours=25)}
        )
        validate.record(db, [warn])
        db.commit()
        assert count(db, "stale") == 2 and count(db, "stale", "0056") == 1


def test_holdings_rules():
    lines = [{"code": "2330", "kind": "stock", "shares": 1000}]
    assert validate.check_holdings("0050", TODAY, lines, None, 1e6, 0.98e6, False, TODAY) == []
    assert rules(validate.check_holdings("0050", TODAY, [], None, None, None, False, TODAY)) == {
        ("empty", "error")
    }
    dup = lines * 2 + [{"code": "2454", "kind": "stock", "shares": -1}]
    got = rules(validate.check_holdings("0050", TODAY, dup, None, None, None, False, TODAY))
    assert {("duplicate_code", "error"), ("negative_shares", "error")} <= got
    assert ("coverage_high", "error") in rules(
        validate.check_holdings("0050", TODAY, lines, None, 1e6, 5e6, False, TODAY)
    )
    # 槓桿 ETF 主要持有期貨，股票市值低是正常的
    assert validate.check_holdings("00631L", TODAY, lines, None, 1e6, 0.3e6, True, TODAY) == []
    assert ("coverage_partial", "warning") in rules(
        validate.check_holdings("0050", TODAY, lines, None, 1e6, 0.3e6, False, TODAY)
    )


def test_rating_rules():
    good = {
        "score": 55,
        "factors": [
            {"name": "a", "score": 60, "weight": 0.6},
            {"name": "b", "score": None, "weight": 0.4},
        ],
    }
    assert validate.check_rating("X", good) == []
    bad = {"score": 120, "factors": [{"name": "a", "score": -5, "weight": 0.5}]}
    assert rules(validate.check_rating("X", bad)) == {
        ("score_range", "error"),
        ("factor_range", "error"),
        ("weights_sum", "error"),
    }


def test_rating_api_records_invalid_scores(client, monkeypatch):
    """評分 API 會驗證結果：正常不留紀錄；算錯時記為 error，觸發 DataQualityErrors 告警"""
    from sqlalchemy import select

    from app.models import DataQualityIssue
    from app.services import rating

    def rating_issues():
        with SessionLocal() as db:
            return [
                (r.rule, r.severity, r.subject)
                for r in db.scalars(
                    select(DataQualityIssue).where(DataQualityIssue.dataset == "rating")
                )
            ]

    client.post("/api/assets", json={"symbol": "AAPL"})
    assert client.get("/api/analysis/AAPL/rating").status_code == 200
    assert rating_issues() == []

    build = rating.build_rating
    monkeypatch.setattr(
        rating, "build_rating", lambda *a, **kw: {**build(*a, **kw), "score": 120.0}
    )
    assert client.get("/api/analysis/AAPL/rating").status_code == 200  # 畫面照常顯示
    assert rating_issues() == [("score_range", "error", "AAPL")]


def test_issues_reach_metrics_and_status(client):
    with SessionLocal() as db:
        validate.record(
            db, [validate.Issue("etf_holdings", "count_drop", "error", "00981A", "驟減")]
        )
        db.commit()
    from app.metrics import BusinessCollector

    samples = {
        (m.name, tuple(sorted(s.labels.items()))): s.value
        for m in BusinessCollector().collect()
        for s in m.samples
    }
    key = ("finapp_data_quality_issues_24h", (("dataset", "etf_holdings"), ("severity", "error")))
    assert samples[key] == 1
    status = client.get("/api/ops/status").json()
    assert status["data_quality"][0]["rule"] == "count_drop"
    assert "etf_holdings" in {j["job"] for j in status["crawl_jobs"]}
