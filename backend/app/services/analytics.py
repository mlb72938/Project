"""金融指標計算：報酬、風險、技術指標、相關性。"""

from collections.abc import Iterable

import numpy as np
import pandas as pd

from app.i18n import tr
from app.services.classify import stock_market

TRADING_DAYS = 252


def _f(x) -> float | None:
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(x) or np.isinf(x) else x


def daily_returns(close: pd.Series) -> pd.Series:
    return close.pct_change().dropna()


def max_drawdown(close: pd.Series) -> float:
    peak = close.cummax()
    return float((close / peak - 1).min())


# ---------------------------------------------------------------- 風險報酬指標
def annualized_mean(rets: pd.Series) -> float:
    """年化平均報酬：日報酬的算術平均 × 252（夏普與 Sortino 的分子）"""
    return float(rets.mean() * TRADING_DAYS)


def sharpe_ratio(rets: pd.Series, risk_free: float) -> float | None:
    """夏普值 =（年化平均報酬 − 無風險利率）/ 年化波動；波動為 0 時回傳 None。

    全站用同一個定義。分子是算術平均，不是畫面上的「年化報酬」（幾何）：資產配置的
    組合報酬是各資產平均報酬的加權和，只有算術平均才成立，兩邊才能互相比較。
    """
    vol = float(rets.std(ddof=1) * np.sqrt(TRADING_DAYS)) if len(rets) > 1 else 0.0
    return (annualized_mean(rets) - risk_free) / vol if vol > 0 else None


def downside_deviation(rets: pd.Series) -> float:
    """年化下檔波動：下跌日報酬的平方和除以「全部」天數（上漲日以 0 計）再開根號。

    只除以下跌天數會高估下檔波動，而且下跌天數越少的商品高估越多。
    """
    if not len(rets):
        return 0.0
    return float(np.sqrt((rets.clip(upper=0) ** 2).mean()) * np.sqrt(TRADING_DAYS))


def sortino_ratio(rets: pd.Series, risk_free: float) -> float | None:
    """Sortino =（年化平均報酬 − 無風險利率）/ 下檔波動；沒有下跌日時回傳 None。"""
    down = downside_deviation(rets)
    return (annualized_mean(rets) - risk_free) / down if down > 0 else None


def paired_returns(close: pd.Series, benchmark: pd.Series) -> pd.DataFrame:
    """商品（第 0 欄）與基準（第 1 欄）的日報酬，只用兩邊都有收盤價的日期。

    先對齊價格再算報酬：只有一邊交易的日子，漲跌會併入下一個共同交易日，兩邊涵蓋的
    天數才相同。先各自算報酬再對齊，會拿一邊兩天的漲跌和另一邊一天的相比。
    """
    both = pd.concat([close, benchmark], axis=1, join="inner").dropna()
    return both.pct_change().dropna()


def beta(paired: pd.DataFrame) -> float | None:
    """paired_returns() 的結果 → Beta；基準沒有波動時回傳 None"""
    var = paired.iloc[:, 1].var() if len(paired) > 1 else 0.0
    return float(paired.cov().iloc[0, 1] / var) if var > 0 else None


def compute_metrics(
    close: pd.Series, risk_free: float = 0.0, benchmark: pd.Series | None = None
) -> dict:
    rets = daily_returns(close)
    n = len(rets)
    period_return = float(close.iloc[-1] / close.iloc[0] - 1)
    ann_ret = float((1 + period_return) ** (TRADING_DAYS / n) - 1) if n > 0 else 0.0
    ann_vol = float(rets.std(ddof=1) * np.sqrt(TRADING_DAYS)) if n > 1 else 0.0
    mdd = max_drawdown(close)
    calmar = ann_ret / abs(mdd) if mdd < 0 else 0.0
    var_95 = float(np.percentile(rets, 5)) if n > 0 else 0.0
    paired = paired_returns(close, benchmark) if benchmark is not None else None
    return {
        "last_close": float(close.iloc[-1]),
        "period_return": period_return,
        "annualized_return": ann_ret,
        "annualized_volatility": ann_vol,
        "sharpe_ratio": sharpe_ratio(rets, risk_free) or 0.0,
        "sortino_ratio": sortino_ratio(rets, risk_free) or 0.0,
        "calmar_ratio": float(calmar),
        "max_drawdown": mdd,
        "var_95": var_95,
        "beta": beta(paired) if paired is not None and len(paired) > 2 else None,
    }


# ---------------------------------------------------------------- 技術指標
def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, min_periods=n, adjust=False).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = _wilder(delta.clip(lower=0), window)
    loss = _wilder(-delta.clip(upper=0), window)
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0).where(gain.notna())


def stochastic_kd(
    high: pd.Series, low: pd.Series, close: pd.Series, n: int = 9
) -> tuple[pd.Series, pd.Series]:
    """台股常用 KD(9,3,3)：K = 2/3 K' + 1/3 RSV，D = 2/3 D' + 1/3 K，初始值 50。"""
    lo, hi = low.rolling(n).min(), high.rolling(n).max()
    rsv = ((close - lo) / (hi - lo).replace(0, np.nan) * 100).to_numpy()
    k = np.full(len(close), np.nan)
    d = np.full(len(close), np.nan)
    pk = pd_ = 50.0
    for i, r in enumerate(rsv):
        if np.isnan(r):
            continue
        pk = 2 / 3 * pk + r / 3
        pd_ = 2 / 3 * pd_ + pk / 3
        k[i], d[i] = pk, pd_
    return pd.Series(k, index=close.index), pd.Series(d, index=close.index)


def indicators(df: pd.DataFrame) -> pd.DataFrame:
    """輸入 OHLCV（index 為日期），回傳所有技術指標欄位。"""
    close = df["close"].astype(float)
    high = df.get("high", close).astype(float)
    low = df.get("low", close).astype(float)
    volume = df.get("volume", pd.Series(0.0, index=df.index)).astype(float)

    out = pd.DataFrame(index=df.index)
    out["open"] = df.get("open", close).astype(float)
    out["high"], out["low"], out["close"], out["volume"] = high, low, close, volume

    # 趨勢：均線、布林
    out["sma20"] = close.rolling(20).mean()
    out["sma60"] = close.rolling(60).mean()
    out["ema12"] = close.ewm(span=12, adjust=False).mean()
    out["ema26"] = close.ewm(span=26, adjust=False).mean()
    std20 = close.rolling(20).std()
    out["bb_upper"] = out["sma20"] + 2 * std20
    out["bb_lower"] = out["sma20"] - 2 * std20
    out["bias20"] = (close / out["sma20"] - 1) * 100

    # 動能：RSI、MACD、KD、威廉、ROC、CCI
    out["rsi14"] = rsi(close)
    out["macd"] = out["ema12"] - out["ema26"]
    out["macd_signal"] = out["macd"].ewm(span=9, adjust=False).mean()
    out["macd_hist"] = out["macd"] - out["macd_signal"]
    out["k"], out["d"] = stochastic_kd(high, low, close)
    hi14, lo14 = high.rolling(14).max(), low.rolling(14).min()
    out["willr14"] = (hi14 - close) / (hi14 - lo14).replace(0, np.nan) * -100
    out["roc12"] = close.pct_change(12) * 100
    tp = (high + low + close) / 3
    tp_sma = tp.rolling(20).mean()
    mad = tp.rolling(20).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
    out["cci20"] = (tp - tp_sma) / (0.015 * mad.replace(0, np.nan))

    # 波動與趨勢強度：ATR、ADX/DI
    prev_close = close.shift()
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(
        axis=1
    )
    atr = _wilder(tr, 14)
    out["atr14"] = atr
    up, down = high.diff(), -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    plus_di = 100 * _wilder(plus_dm, 14) / atr.replace(0, np.nan)
    minus_di = 100 * _wilder(minus_dm, 14) / atr.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    out["plus_di"], out["minus_di"], out["adx14"] = plus_di, minus_di, _wilder(dx, 14)

    # 量能：OBV、MFI
    out["obv"] = (np.sign(close.diff()).fillna(0) * volume).cumsum()
    mf = tp * volume
    pos = mf.where(tp > tp.shift(), 0.0).rolling(14).sum()
    neg = mf.where(tp < tp.shift(), 0.0).rolling(14).sum()
    out["mfi14"] = (100 - 100 / (1 + pos / neg.replace(0, np.nan))).where(neg != 0, 100.0)
    out.loc[pos.isna(), "mfi14"] = np.nan
    return out


def signals(ind: pd.DataFrame) -> list[str]:
    """依最新指標產生簡易文字訊號（僅供參考，非投資建議）。"""
    out: list[str] = []
    if len(ind) < 2:
        return out
    last, prev = ind.iloc[-1], ind.iloc[-2]
    ok = pd.notna

    if ok(last.rsi14):
        v = f"{last.rsi14:.1f}"
        if last.rsi14 >= 70:
            out.append(tr("RSI {value}：超買區", value=v))
        elif last.rsi14 <= 30:
            out.append(tr("RSI {value}：超賣區", value=v))
    if ok(last.sma20) and ok(last.sma60) and ok(prev.sma20) and ok(prev.sma60):
        if prev.sma20 <= prev.sma60 and last.sma20 > last.sma60:
            out.append(tr("SMA20 向上穿越 SMA60：黃金交叉"))
        elif prev.sma20 >= prev.sma60 and last.sma20 < last.sma60:
            out.append(tr("SMA20 向下穿越 SMA60：死亡交叉"))
        else:
            out.append(tr("均線排列：多頭") if last.sma20 > last.sma60 else tr("均線排列：空頭"))
    if ok(last.bb_upper) and last.close > last.bb_upper:
        out.append(tr("收盤價突破布林上軌"))
    elif ok(last.bb_lower) and last.close < last.bb_lower:
        out.append(tr("收盤價跌破布林下軌"))
    if ok(last.macd) and ok(last.macd_signal) and ok(prev.macd) and ok(prev.macd_signal):
        if prev.macd <= prev.macd_signal and last.macd > last.macd_signal:
            out.append(tr("MACD 黃金交叉"))
        elif prev.macd >= prev.macd_signal and last.macd < last.macd_signal:
            out.append(tr("MACD 死亡交叉"))
        else:
            out.append(
                tr("MACD 位於訊號線之上")
                if last.macd > last.macd_signal
                else tr("MACD 位於訊號線之下")
            )
    if ok(last.k) and ok(last.d) and ok(prev.k) and ok(prev.d):
        k = f"{last.k:.1f}"
        if prev.k <= prev.d and last.k > last.d:
            out.append(
                tr("KD 黃金交叉（低檔）：K={k}", k=k)
                if last.k < 20
                else tr("KD 黃金交叉：K={k}", k=k)
            )
        elif prev.k >= prev.d and last.k < last.d:
            out.append(
                tr("KD 死亡交叉（高檔）：K={k}", k=k)
                if last.k > 80
                else tr("KD 死亡交叉：K={k}", k=k)
            )
        elif last.k > 80:
            out.append(tr("KD 高檔鈍化區：K={k}", k=k))
        elif last.k < 20:
            out.append(tr("KD 低檔區：K={k}", k=k))
    if ok(last.adx14):
        v = f"{last.adx14:.1f}"
        if last.adx14 >= 25:
            out.append(
                tr("ADX {value}：上升趨勢明確", value=v)
                if last.plus_di > last.minus_di
                else tr("ADX {value}：下降趨勢明確", value=v)
            )
        elif last.adx14 < 20:
            out.append(tr("ADX {value}：盤整、無明顯趨勢", value=v))
    if ok(last.willr14):
        v = f"{last.willr14:.1f}"
        if last.willr14 >= -20:
            out.append(tr("威廉指標 {value}：超買", value=v))
        elif last.willr14 <= -80:
            out.append(tr("威廉指標 {value}：超賣", value=v))
    if ok(last.cci20):
        v = f"{last.cci20:.0f}"
        if last.cci20 > 100:
            out.append(tr("CCI {value}：強勢區", value=v))
        elif last.cci20 < -100:
            out.append(tr("CCI {value}：弱勢區", value=v))
    if ok(last.mfi14):
        v = f"{last.mfi14:.1f}"
        if last.mfi14 >= 80:
            out.append(tr("MFI {value}：資金過熱", value=v))
        elif last.mfi14 <= 20:
            out.append(tr("MFI {value}：資金過冷", value=v))
    if ok(last.bias20) and abs(last.bias20) >= 10:
        out.append(tr("20 日乖離率 {pct}：偏離均線較大", pct=f"{last.bias20:+.1f}%"))
    return out


def indicator_records(ind: pd.DataFrame) -> list[dict]:
    return [{"date": idx, **{k: _f(v) for k, v in row.items()}} for idx, row in ind.iterrows()]


# ---------------------------------------------------------------- 多商品
# 跨市場的相關性用 5 個交易日（約一週）的報酬。台股收盤比美股早十幾個小時，同一天的消息會
# 落在不同天的日報酬，用日報酬算，追蹤同一指數的台、美 ETF 相關性只有 0.1 左右
CROSS_MARKET_CORR_DAYS = 5
MIN_CORR_BARS = 30  # 共同交易日太少時，5 日報酬幾乎沒有獨立樣本


def correlation_days(symbols: Iterable[str]) -> int:
    """相關性用幾個交易日的報酬：全部是台股或全部是美股時收盤時間相同，用日報酬；其他用 5 日。

    整張表用同一種算法，才能互相比較；混用也可能讓共變異數矩陣無法求解。
    """
    markets = {stock_market(s) for s in symbols}
    return 1 if markets in ({"TW"}, {"US"}) else CROSS_MARKET_CORR_DAYS


def correlation(prices: pd.DataFrame) -> pd.DataFrame | None:
    """相關係數矩陣（prices 的欄位是商品代號，已對齊共同交易日）；共同交易日不足時回傳 None。

    5 日報酬每天都取一次（區間重疊），不是每週取一筆，短期間才有足夠的樣本。
    """
    if len(prices) < MIN_CORR_BARS:
        return None
    return prices.pct_change(correlation_days(prices.columns)).dropna().corr()


def annual_covariance(prices: pd.DataFrame) -> np.ndarray:
    """年化共變異數：各檔的波動用日報酬（和其他頁面一致），彼此的相關性見 correlation()。"""
    rets = prices.pct_change().dropna()
    corr = correlation(prices)
    if corr is None:  # 剛上市等歷史太短的商品：退回日報酬
        return rets.cov().to_numpy() * TRADING_DAYS
    c = corr.fillna(0.0).to_numpy(copy=True)  # 價格完全不動的商品沒有相關係數
    np.fill_diagonal(c, 1.0)
    vol = rets.std(ddof=1).to_numpy() * np.sqrt(TRADING_DAYS)
    return c * np.outer(vol, vol)


def compare(closes: dict[str, pd.Series]) -> tuple[list[dict], dict[str, dict[str, float]]]:
    frame = pd.DataFrame(closes).dropna()
    if frame.empty:
        return [], {}
    normalized = frame / frame.iloc[0] * 100
    records = [
        {"date": idx.isoformat(), **{k: round(float(v), 4) for k, v in row.items()}}
        for idx, row in normalized.iterrows()
    ]
    corr = correlation(frame)
    if corr is None:
        return records, {}
    # 算不出來的組合（價格完全不動）不放進結果，畫面顯示「—」
    return records, {r: row.dropna().round(4).to_dict() for r, row in corr.iterrows()}


def portfolio_risk(
    closes: dict[str, pd.Series], weights: dict[str, float], risk_free: float = 0.0
) -> tuple[float | None, float | None]:
    frame = pd.DataFrame(closes).dropna()
    if len(frame) < 3 or not weights:
        return None, None
    rets = frame.pct_change().dropna()
    w = np.array([weights.get(c, 0.0) for c in rets.columns])
    port = rets.values @ w
    ann_vol = float(np.sqrt(max(w @ annual_covariance(frame) @ w, 0)))
    ann_ret = float(np.mean(port) * TRADING_DAYS)
    sharpe = (ann_ret - risk_free) / ann_vol if ann_vol > 0 else None
    return ann_vol, sharpe


def _change(last: float, base: float, diff: bool) -> float:
    """漲跌幅；diff=True 時是差額（利率用，基期可能是 0%，不能相除）"""
    return round(float(last - base), 4) if diff else float(last / base - 1)


def period_change(close: pd.Series, days: int, diff: bool = False) -> float | None:
    if len(close) <= days:
        return None
    return _change(close.iloc[-1], close.iloc[-1 - days], diff)


def ytd_change(close: pd.Series, diff: bool = False) -> float | None:
    if close.empty:
        return None
    last_date = pd.Timestamp(close.index[-1])
    prior = close[[pd.Timestamp(d).year < last_date.year for d in close.index]]
    if prior.empty:
        return None
    return _change(close.iloc[-1], prior.iloc[-1], diff)
