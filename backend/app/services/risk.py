"""依時間長短區分的風險係數與滾動風險。"""

import numpy as np
import pandas as pd

from app.i18n import tk, tr
from app.services.analytics import (
    TRADING_DAYS,
    beta,
    downside_deviation,
    paired_returns,
    sharpe_ratio,
    sortino_ratio,
)
from app.services.market_data import period_bars

HORIZONS: list[tuple[str, str, int]] = [
    ("1M", tk("1 個月"), 21),
    ("3M", tk("3 個月"), 63),
    ("6M", tk("6 個月"), 126),
    ("1Y", tk("1 年"), 252),
    ("3Y", tk("3 年"), 756),
    ("5Y", tk("5 年"), 1260),
]

# 依年化波動度對應的風險等級（參考國內基金 RR1~RR5 的概念，僅為近似分類）
RR_LEVELS = [
    (0.05, "RR1", tk("低風險")),
    (0.10, "RR2", tk("中低風險")),
    (0.18, "RR3", tk("中風險")),
    (0.30, "RR4", tk("中高風險")),
    (float("inf"), "RR5", tk("高風險")),
]


def risk_grade(vol: float) -> tuple[str, str]:
    """年化波動 → (RR 等級, 依目前語言的說明)"""
    for limit, code, label in RR_LEVELS:
        if vol < limit:
            return code, tr(label)
    return "RR5", tr(RR_LEVELS[-1][2])


def _safe(x) -> float | None:
    if x is None:
        return None
    x = float(x)
    return None if np.isnan(x) or np.isinf(x) else x


def window_metrics(
    close: pd.Series, bench: pd.Series | None, risk_free: float
) -> dict[str, float | None]:
    rets = close.pct_change().dropna()
    n = len(rets)
    total = float(close.iloc[-1] / close.iloc[0] - 1)
    ann_ret = (1 + total) ** (TRADING_DAYS / n) - 1 if n else 0.0
    vol = float(rets.std(ddof=1) * np.sqrt(TRADING_DAYS)) if n > 1 else 0.0
    mdd = float((close / close.cummax() - 1).min())
    var95 = float(np.percentile(rets, 5)) if n else 0.0
    tail = rets[rets <= var95]
    cvar95 = float(tail.mean()) if len(tail) else var95

    b = corr = None
    if bench is not None and len(paired := paired_returns(close, bench)) > 5:
        b = beta(paired)
        corr = paired.corr().iloc[0, 1]
    return {
        "total_return": total,
        "annualized_return": _safe(ann_ret),
        "volatility": vol,
        "downside_volatility": downside_deviation(rets),
        "sharpe": _safe(sharpe_ratio(rets, risk_free)),
        "sortino": _safe(sortino_ratio(rets, risk_free)),
        "max_drawdown": mdd,
        "calmar": _safe(ann_ret / abs(mdd)) if mdd < 0 else None,
        "var_95": var95,
        "cvar_95": cvar95,
        "beta": _safe(b),
        "correlation": _safe(corr),
        "win_rate": float((rets > 0).mean()) if n else None,
        "best_day": float(rets.max()) if n else None,
        "worst_day": float(rets.min()) if n else None,
    }


def horizon_table(close: pd.Series, bench: pd.Series | None, risk_free: float) -> list[dict]:
    rows = []
    for key, label, days in HORIZONS:
        if len(close) < days * 0.9 + 1:  # 資料不足 90% 就不計算
            continue
        window = close.tail(days + 1)
        b = bench.loc[bench.index >= window.index[0]] if bench is not None else None
        m = window_metrics(window, b, risk_free)
        code, level = risk_grade(m["volatility"])
        rows.append(
            {"horizon": key, "label": tr(label), "days": days, **m, "rr": code, "risk_level": level}
        )
    return rows


def rolling_series(
    close: pd.Series,
    bench: pd.Series | None,
    window: int = 63,
    points: int = period_bars("5y"),
    risk_free: float = 0.0,
) -> list[dict]:
    """回傳最近 points 天，涵蓋頁面上能選的最長期間；顯示哪一段由前端決定。

    Beta 以「共同交易日」滾動，其他指標用商品自己的交易日。

    只有商品交易的日子（例：美股休市時的原油期貨）Beta 是空值，圖表會連過去；以前把這天的
    空值留在視窗裡，之後整個視窗長度都算不出 Beta。
    """
    rets = close.pct_change()
    vol = rets.rolling(window).std() * np.sqrt(TRADING_DAYS)
    mean = rets.rolling(window).mean() * TRADING_DAYS
    sharpe = (mean - risk_free) / vol.replace(0, np.nan)
    drawdown = close / close.cummax() - 1
    df = pd.DataFrame({"close": close, "vol": vol, "sharpe": sharpe, "drawdown": drawdown})
    if bench is not None:
        paired = paired_returns(close, bench)
        r, b = paired.iloc[:, 0], paired.iloc[:, 1]
        df["beta"] = r.rolling(window).cov(b) / b.rolling(window).var().replace(0, np.nan)
    df = df.tail(points)
    return [{"date": idx, **{k: _safe(v) for k, v in row.items()}} for idx, row in df.iterrows()]


def default_benchmark(symbol: str) -> str:
    s = symbol.upper()
    if s.endswith(".TW") or s.endswith(".TWO"):
        return "^TWII"
    if s.endswith("-USD"):
        return "BTC-USD" if s != "BTC-USD" else "^GSPC"
    return "^GSPC"
