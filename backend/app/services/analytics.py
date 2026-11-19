"""金融指標計算：報酬、風險、技術指標、相關性。"""

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def _f(x) -> float | None:
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return None
    return float(x)


def daily_returns(close: pd.Series) -> pd.Series:
    return close.pct_change().dropna()


def max_drawdown(close: pd.Series) -> float:
    peak = close.cummax()
    return float((close / peak - 1).min())


def compute_metrics(
    close: pd.Series, risk_free: float = 0.0, benchmark: pd.Series | None = None
) -> dict:
    rets = daily_returns(close)
    n = len(rets)
    period_return = float(close.iloc[-1] / close.iloc[0] - 1)
    ann_ret = float((1 + period_return) ** (TRADING_DAYS / n) - 1) if n > 0 else 0.0
    ann_vol = float(rets.std(ddof=1) * np.sqrt(TRADING_DAYS)) if n > 1 else 0.0
    sharpe = (ann_ret - risk_free) / ann_vol if ann_vol > 0 else 0.0
    var_95 = float(np.percentile(rets, 5)) if n > 0 else 0.0
    beta = None
    if benchmark is not None:
        joined = pd.concat([rets, daily_returns(benchmark)], axis=1, join="inner").dropna()
        if len(joined) > 2 and joined.iloc[:, 1].var() > 0:
            beta = float(joined.cov().iloc[0, 1] / joined.iloc[:, 1].var())
    return {
        "last_close": float(close.iloc[-1]),
        "period_return": period_return,
        "annualized_return": ann_ret,
        "annualized_volatility": ann_vol,
        "sharpe_ratio": float(sharpe),
        "max_drawdown": max_drawdown(close),
        "var_95": var_95,
        "beta": beta,
    }


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0).where(gain.notna())


def indicators(close: pd.Series) -> pd.DataFrame:
    df = pd.DataFrame({"close": close})
    df["sma20"] = close.rolling(20).mean()
    df["sma60"] = close.rolling(60).mean()
    std20 = close.rolling(20).std()
    df["bb_upper"] = df["sma20"] + 2 * std20
    df["bb_lower"] = df["sma20"] - 2 * std20
    df["rsi14"] = rsi(close)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    return df


def signals(ind: pd.DataFrame) -> list[str]:
    """依最新指標產生簡易文字訊號（僅供參考，非投資建議）。"""
    out: list[str] = []
    last = ind.iloc[-1]
    if pd.notna(last.rsi14):
        if last.rsi14 >= 70:
            out.append(f"RSI {last.rsi14:.1f}：處於超買區")
        elif last.rsi14 <= 30:
            out.append(f"RSI {last.rsi14:.1f}：處於超賣區")
    if pd.notna(last.sma20) and pd.notna(last.sma60) and len(ind) > 1:
        prev = ind.iloc[-2]
        if prev.sma20 <= prev.sma60 and last.sma20 > last.sma60:
            out.append("SMA20 向上穿越 SMA60：黃金交叉")
        elif prev.sma20 >= prev.sma60 and last.sma20 < last.sma60:
            out.append("SMA20 向下穿越 SMA60：死亡交叉")
        else:
            trend = "多頭" if last.sma20 > last.sma60 else "空頭"
            out.append(f"均線排列：{trend}")
    if pd.notna(last.bb_upper) and last.close > last.bb_upper:
        out.append("收盤價突破布林上軌")
    elif pd.notna(last.bb_lower) and last.close < last.bb_lower:
        out.append("收盤價跌破布林下軌")
    if pd.notna(last.macd) and pd.notna(last.macd_signal):
        out.append("MACD 位於訊號線之上" if last.macd > last.macd_signal else "MACD 位於訊號線之下")
    return out


def indicator_records(ind: pd.DataFrame) -> list[dict]:
    return [{"date": idx, **{k: _f(v) for k, v in row.items()}} for idx, row in ind.iterrows()]


def compare(closes: dict[str, pd.Series]) -> tuple[list[dict], dict[str, dict[str, float]]]:
    frame = pd.DataFrame(closes).dropna()
    if frame.empty:
        return [], {}
    normalized = frame / frame.iloc[0] * 100
    records = [
        {"date": idx.isoformat(), **{k: round(float(v), 4) for k, v in row.items()}}
        for idx, row in normalized.iterrows()
    ]
    corr = frame.pct_change().dropna().corr().round(4)
    corr_dict = {r: {c: float(corr.loc[r, c]) for c in corr.columns} for r in corr.index}
    return records, corr_dict


def portfolio_risk(
    closes: dict[str, pd.Series], weights: dict[str, float], risk_free: float = 0.0
) -> tuple[float | None, float | None]:
    frame = pd.DataFrame(closes).dropna()
    if len(frame) < 3 or not weights:
        return None, None
    rets = frame.pct_change().dropna()
    w = np.array([weights.get(c, 0.0) for c in rets.columns])
    port = rets.values @ w
    ann_vol = float(np.std(port, ddof=1) * np.sqrt(TRADING_DAYS))
    ann_ret = float(np.mean(port) * TRADING_DAYS)
    sharpe = (ann_ret - risk_free) / ann_vol if ann_vol > 0 else None
    return ann_vol, sharpe
