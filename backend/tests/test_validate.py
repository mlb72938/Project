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
