"""爬蟲資料驗證。

- error：資料明顯錯誤（例如持股數為負、持股家數單日驟減一半以上、單位換算錯誤），不寫入，沿用舊資料
- warning：可疑但可能合理（例如折溢價超過 5%、申贖增減與單位數差額不符），照常寫入並記錄

結果寫入 data_quality_issues，後端 /metrics 以 finapp_data_quality_issues_24h 輸出，
Prometheus 告警規則 DataQualityErrors 會在近 24 小時出現 error 時觸發。
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import DataQualityIssue

ERROR, WARNING = "error", "warning"
RETENTION_DAYS = 30
STALE_DAYS = 7
NAME_ARTIFACTS = ("&amp;", "&lt;", "&gt;", "&#", "原名", "收益平準金")


@dataclass(frozen=True)
class Issue:
    dataset: str
    rule: str
    severity: str
    subject: str
    message: str


def has_errors(issues: list[Issue]) -> bool:
    return any(i.severity == ERROR for i in issues)


def record(db: Session, issues: list[Issue]) -> None:
    """寫入驗證結果並清除超過保留期限的舊紀錄（呼叫端負責 commit）"""
    for i in issues:
        db.add(
            DataQualityIssue(
                dataset=i.dataset,
                rule=i.rule,
                severity=i.severity,
                subject=i.subject[:50],
                message=i.message[:500],
            )
        )
    cutoff = datetime.now(UTC) - timedelta(days=RETENTION_DAYS)
    db.execute(delete(DataQualityIssue).where(DataQualityIssue.created_at < cutoff))


# ---------------------------------------------------------------- 名稱


def check_name(dataset: str, code: str, name: str) -> list[Issue]:
    out = []
    if not name:
        out.append(Issue(dataset, "name_missing", WARNING, code, "沒有名稱"))
    elif any(a in name for a in NAME_ARTIFACTS):
        out.append(Issue(dataset, "name_not_clean", WARNING, code, f"名稱含未清理的字元：{name}"))
    elif len(name) > 24:
        out.append(
            Issue(dataset, "name_too_long", WARNING, code, f"名稱過長（可能是法定全名）：{name}")
        )
    return out


# ---------------------------------------------------------------- 台股 ETF 淨值與申贖


def check_tw_etf(
    code: str,
    row: dict,
    prev_units: float | None,
    gap: bool,
    today: date,
) -> list[Issue]:
    ds = "tw_etf_info"
    out = check_name(ds, code, row.get("name", ""))
    units = row.get("units")
    if units is None:
        # 只出現在基本資料、不在 MIS 的 ETF（尚未掛牌或已下市）：沒有單位數是正常的，不記錄申贖
        return out
    if units <= 0:
        out.append(Issue(ds, "units_invalid", ERROR, code, f"已發行單位數不合理：{units}"))
        return out
    change = row.get("units_change")
    if change is not None and change % 1000:
        out.append(
            Issue(ds, "units_change_not_lot", WARNING, code, f"申贖單位數不是整張：{change}")
        )
    if change is not None and prev_units is not None and not gap:
        diff = units - prev_units
        if abs(diff - change) > 0.5:
            out.append(
                Issue(
                    ds,
                    "units_change_mismatch",
                    WARNING,
                    code,
                    f"官方增減 {change:,.0f} 與單位數差額 {diff:,.0f} 不符",
                )
            )
    prem = row.get("premium_pct")
    if prem is not None and abs(prem) > 5:
        out.append(Issue(ds, "premium_extreme", WARNING, code, f"折溢價 {prem:+.2f}%"))
    qd = row.get("quote_date")
    if qd and (today - qd).days > STALE_DAYS:
        out.append(Issue(ds, "stale", WARNING, code, f"資料日期 {qd} 已超過 {STALE_DAYS} 天"))
    return out


# ---------------------------------------------------------------- ETF 持股張數


def check_holdings(
    code: str,
    as_of: date,
    lines: list[dict],
    prev_stock_count: int | None,
    aum: float | None,
    stock_value: float | None,
    leveraged: bool,
    today: date,
) -> list[Issue]:
    """lines: [{code, kind, shares}]；stock_value 為台股持股 Σ(股數 × 收盤價)。"""
    ds = "etf_holdings"
    out: list[Issue] = []
    if not lines:
        return [Issue(ds, "empty", ERROR, code, "投信回傳的持股是空的")]
    codes = [x["code"] for x in lines]
    if len(codes) != len(set(codes)):
        out.append(Issue(ds, "duplicate_code", ERROR, code, "持股代號重複"))
    if any(x["shares"] < 0 for x in lines):
        out.append(Issue(ds, "negative_shares", ERROR, code, "持股數為負"))
    stocks = sum(1 for x in lines if x["kind"] == "stock")
    if prev_stock_count and prev_stock_count >= 10 and stocks < prev_stock_count * 0.5:
        out.append(
            Issue(
                ds,
                "count_drop",
                ERROR,
                code,
                f"持股家數由 {prev_stock_count} 驟減為 {stocks}，可能是網站改版造成解析錯誤",
            )
        )
    if aum and stock_value is not None and stocks:
        cov = stock_value / aum
        if cov > 1.2:
            out.append(
                Issue(
                    ds,
                    "coverage_high",
                    ERROR,
                    code,
                    f"持股市值為規模的 {cov:.0%}，股數單位可能錯誤",
                )
            )
        elif cov < 0.01:
            out.append(
                Issue(
                    ds,
                    "coverage_low",
                    ERROR,
                    code,
                    f"持股市值只有規模的 {cov:.2%}，股數單位可能錯誤",
                )
            )
        elif cov < 0.5 and not leveraged:
            out.append(Issue(ds, "coverage_partial", WARNING, code, f"持股市值為規模的 {cov:.0%}"))
    if (today - as_of).days > STALE_DAYS:
        out.append(Issue(ds, "stale", WARNING, code, f"持股日期 {as_of} 已超過 {STALE_DAYS} 天"))
    return out


# ---------------------------------------------------------------- 評分


def check_rating(symbol: str, result: dict) -> list[Issue]:
    ds = "rating"
    out = []
    if not 0 <= result["score"] <= 100:
        out.append(Issue(ds, "score_range", ERROR, symbol, f"總分 {result['score']} 超出 0～100"))
    for f in result["factors"]:
        if f["score"] is not None and not 0 <= f["score"] <= 100:
            out.append(Issue(ds, "factor_range", ERROR, symbol, f"{f['name']} 分數 {f['score']}"))
    total = sum(f["weight"] for f in result["factors"])
    if result["factors"] and any(f["weight"] for f in result["factors"]) and abs(total - 1) > 0.01:
        out.append(Issue(ds, "weights_sum", ERROR, symbol, f"權重合計 {total:.3f}"))
    return out
