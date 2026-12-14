"""爬蟲資料驗證。

- error：資料明顯錯誤（例如持股數為負、持股家數單日驟減一半以上、單位換算錯誤），不寫入，沿用舊資料
- warning：可疑但可能合理（例如折溢價超過 5%、申贖增減與單位數差額不符），照常寫入並記錄

結果寫入 data_quality_issues，後端 /metrics 以 finapp_data_quality_issues_24h 輸出，
Prometheus 告警規則 DataQualityErrors 會在近 24 小時出現 error 時觸發。
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.i18n import tk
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


REPEAT_WINDOW = timedelta(hours=24)


def record(db: Session, issues: list[Issue]) -> None:
    """寫入驗證結果並清除超過保留期限的舊紀錄（呼叫端負責 commit）。

    每輪爬蟲會重新檢查同一份資料：24 小時內內容相同的 warning 只記一次。error 每次都記，
    告警依近 24 小時的 error 筆數判斷，少記會在問題還在時誤報恢復。
    """
    past = DataQualityIssue
    seen = {
        tuple(r)
        for r in db.execute(
            select(past.dataset, past.rule, past.subject, past.message).where(
                past.severity == WARNING, past.created_at >= datetime.now(UTC) - REPEAT_WINDOW
            )
        )
    }
    for i in issues:
        key = (i.dataset, i.rule, i.subject[:50], i.message[:500])
        if i.severity == WARNING and key in seen:
            continue
        seen.add(key)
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
        out.append(Issue(dataset, "name_missing", WARNING, code, tk("沒有名稱")))
    elif any(a in name for a in NAME_ARTIFACTS):
        msg = tk("名稱含未清理的字元：{name}").format(name=name)
        out.append(Issue(dataset, "name_not_clean", WARNING, code, msg))
    elif len(name) > 24:
        msg = tk("名稱過長（可能是法定全名）：{name}").format(name=name)
        out.append(Issue(dataset, "name_too_long", WARNING, code, msg))
    return out


# ---------------------------------------------------------------- 台股 ETF 淨值與申贖


def check_tw_etf(
    code: str,
    row: dict,
    prev_units: float | None,
    gap: bool,
    today: date,
    prev_diff: float | None = None,
) -> list[Issue]:
    """prev_units：前一個交易日的單位數；prev_diff：前一個交易日的單位數變化"""
    ds = "tw_etf_info"
    out = check_name(ds, code, row.get("name", ""))
    units = row.get("units")
    if units is None:
        # 只出現在基本資料、不在 MIS 的 ETF（尚未掛牌或已下市）：沒有單位數是正常的，不記錄申贖
        return out
    if units <= 0:
        msg = tk("已發行單位數不合理：{n}").format(n=units)
        out.append(Issue(ds, "units_invalid", ERROR, code, msg))
        return out
    change = row.get("units_change")
    if change is not None and change % 1000:
        msg = tk("申贖單位數不是整張：{n}").format(n=change)
        out.append(Issue(ds, "units_change_not_lot", WARNING, code, msg))
    if change is not None and prev_units is not None and not gap:
        diff = units - prev_units
        # 海外、債券、槓桿 ETF 的官方增減晚一天公布，等於前一天的單位數變化，是正常情形
        lagged = prev_diff is not None and abs(prev_diff - change) <= 0.5
        if abs(diff - change) > 0.5 and not lagged:
            out.append(
                Issue(
                    ds,
                    "units_change_mismatch",
                    WARNING,
                    code,
                    tk("官方增減 {change} 與單位數差額 {diff} 不符").format(
                        change=f"{change:,.0f}", diff=f"{diff:,.0f}"
                    ),
                )
            )
    prem = row.get("premium_pct")
    if prem is not None and abs(prem) > 5:
        msg = tk("折溢價 {pct}").format(pct=f"{prem:+.2f}%")
        out.append(Issue(ds, "premium_extreme", WARNING, code, msg))
    qd = row.get("quote_date")
    if qd and (today - qd).days > STALE_DAYS:
        msg = tk("資料日期 {date} 已超過 {days} 天").format(date=qd, days=STALE_DAYS)
        out.append(Issue(ds, "stale", WARNING, code, msg))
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
        return [Issue(ds, "empty", ERROR, code, tk("投信回傳的持股是空的"))]
    codes = [x["code"] for x in lines]
    if len(codes) != len(set(codes)):
        out.append(Issue(ds, "duplicate_code", ERROR, code, tk("持股代號重複")))
    if any(x["shares"] < 0 for x in lines):
        out.append(Issue(ds, "negative_shares", ERROR, code, tk("持股數為負")))
    stocks = sum(1 for x in lines if x["kind"] == "stock")
    if prev_stock_count and prev_stock_count >= 10 and stocks < prev_stock_count * 0.5:
        out.append(
            Issue(
                ds,
                "count_drop",
                ERROR,
                code,
                tk("持股家數由 {prev} 驟減為 {n}，可能是網站改版造成解析錯誤").format(
                    prev=prev_stock_count, n=stocks
                ),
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
                    tk("持股市值為規模的 {pct}，股數單位可能錯誤").format(pct=f"{cov:.0%}"),
                )
            )
        elif cov < 0.01:
            out.append(
                Issue(
                    ds,
                    "coverage_low",
                    ERROR,
                    code,
                    tk("持股市值只有規模的 {pct}，股數單位可能錯誤").format(pct=f"{cov:.2%}"),
                )
            )
        elif cov < 0.5 and not leveraged:
            msg = tk("持股市值為規模的 {pct}").format(pct=f"{cov:.0%}")
            out.append(Issue(ds, "coverage_partial", WARNING, code, msg))
    if (today - as_of).days > STALE_DAYS:
        msg = tk("持股日期 {date} 已超過 {days} 天").format(date=as_of, days=STALE_DAYS)
        out.append(Issue(ds, "stale", WARNING, code, msg))
    return out


# ---------------------------------------------------------------- 評分


def check_rating(symbol: str, result: dict) -> list[Issue]:
    ds = "rating"
    out = []
    if not 0 <= result["score"] <= 100:
        msg = tk("總分 {score} 超出 0～100").format(score=result["score"])
        out.append(Issue(ds, "score_range", ERROR, symbol, msg))
    for f in result["factors"]:
        if f["score"] is not None and not 0 <= f["score"] <= 100:
            msg = tk("{factor} 分數 {score}").format(
                factor=f.get("key") or f["name"], score=f["score"]
            )
            out.append(Issue(ds, "factor_range", ERROR, symbol, msg))
    total = sum(f["weight"] for f in result["factors"])
    if result["factors"] and any(f["weight"] for f in result["factors"]) and abs(total - 1) > 0.01:
        msg = tk("權重合計 {total}").format(total=f"{total:.3f}")
        out.append(Issue(ds, "weights_sum", ERROR, symbol, msg))
    return out
