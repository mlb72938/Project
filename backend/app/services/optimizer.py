"""現代投資組合理論（MPT）：效率前緣、最小變異、最大夏普、風險平價、回測。

限制：只能做多（權重 ≥ 0）、權重總和 = 1、單一資產權重 ≤ max_weight。
注意：預期報酬以歷史平均估計，對樣本期間非常敏感，結果僅供參考。
"""

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from app.i18n import tk, tr
from app.services.analytics import TRADING_DAYS, annual_covariance, correlation, correlation_days


class OptimizationError(ValueError):
    pass


def _stats(w: np.ndarray, mu: np.ndarray, cov: np.ndarray, rf: float) -> dict:
    ret = float(w @ mu)
    vol = float(np.sqrt(max(w @ cov @ w, 0)))
    return {"ret": ret, "vol": vol, "sharpe": (ret - rf) / vol if vol > 0 else None}


def _solve(fun, n: int, max_w: float, extra: list | None = None, x0=None) -> np.ndarray:
    cons = [{"type": "eq", "fun": lambda w: w.sum() - 1}] + (extra or [])
    x0 = np.full(n, 1 / n) if x0 is None else x0
    res = minimize(
        fun,
        x0,
        method="SLSQP",
        bounds=[(0, max_w)] * n,
        constraints=cons,
        options={"maxiter": 500, "ftol": 1e-10},
    )
    if not res.success:
        raise OptimizationError(res.message)
    w = np.clip(res.x, 0, None)
    return w / w.sum()


def min_variance(cov: np.ndarray, max_w: float) -> np.ndarray:
    return _solve(lambda w: w @ cov @ w, len(cov), max_w)


def max_sharpe(mu: np.ndarray, cov: np.ndarray, rf: float, max_w: float) -> np.ndarray:
    def neg(w):
        vol = np.sqrt(w @ cov @ w)
        return -(w @ mu - rf) / vol if vol > 0 else 0

    return _solve(neg, len(mu), max_w)


def risk_parity(cov: np.ndarray, max_w: float) -> np.ndarray:
    """風險平價：每項資產對組合風險的貢獻相等。"""
    n = len(cov)

    def obj(w):
        port_var = w @ cov @ w
        rc = w * (cov @ w) / port_var
        return float(((rc - 1 / n) ** 2).sum()) * 1e3

    inv_vol = 1 / np.sqrt(np.diag(cov))
    return _solve(obj, n, max_w, x0=inv_vol / inv_vol.sum())


def max_return_feasible(mu: np.ndarray, max_w: float) -> float:
    """在權重上限下可達到的最高報酬（貪婪法：依報酬高低填滿權重）"""
    remain, total = 1.0, 0.0
    for i in np.argsort(-mu):
        take = min(max_w, remain)
        total += take * mu[i]
        remain -= take
        if remain <= 1e-12:
            break
    return total


def frontier(mu: np.ndarray, cov: np.ndarray, max_w: float, points: int = 30) -> list[dict]:
    w_min = min_variance(cov, max_w)
    r_lo = float(w_min @ mu)
    r_hi = max_return_feasible(mu, max_w)
    out, x0 = [], w_min
    for target in np.linspace(r_lo, r_hi, points):
        try:
            w = _solve(
                lambda w: w @ cov @ w,
                len(mu),
                max_w,
                [{"type": "eq", "fun": lambda w, t=target: w @ mu - t}],
                x0=x0,
            )
        except OptimizationError:
            continue
        x0 = w
        out.append(
            {
                "ret": float(w @ mu),
                "vol": float(np.sqrt(w @ cov @ w)),
                "weights": w.round(4).tolist(),
            }
        )
    return out


def random_cloud(mu, cov, rf: float, n: int = 1500, seed: int = 7) -> list[dict]:
    rng = np.random.default_rng(seed)
    w = rng.dirichlet(np.ones(len(mu)) * 0.6, n)
    rets = w @ mu
    vols = np.sqrt(np.einsum("ij,jk,ik->i", w, cov, w))
    return [
        {
            "ret": round(float(r), 5),
            "vol": round(float(v), 5),
            "sharpe": round(float((r - rf) / v), 3) if v > 0 else None,
        }
        for r, v in zip(rets, vols, strict=True)
    ]


def backtest(returns: pd.DataFrame, w: np.ndarray) -> tuple[pd.Series, dict]:
    """每日再平衡至目標權重的歷史回測（未計交易成本）"""
    port = returns.values @ w
    equity = pd.Series(np.cumprod(1 + port), index=returns.index)
    mdd = float((equity / equity.cummax() - 1).min())
    total = float(equity.iloc[-1] - 1)
    return equity, {"total_return": total, "max_drawdown": mdd}


def risk_contributions(w: np.ndarray, cov: np.ndarray) -> list[float]:
    var = w @ cov @ w
    if var <= 0:
        return [0.0] * len(w)
    return (w * (cov @ w) / var).round(4).tolist()


def optimize(
    closes: dict[str, pd.Series],
    current_weights: dict[str, float] | None,
    rf: float,
    max_weight: float = 1.0,
) -> dict:
    prices = pd.DataFrame(closes).dropna()
    symbols = list(prices.columns)
    n = len(symbols)
    if n < 2:
        raise OptimizationError(tk("至少需要 2 檔商品"))
    if len(prices) < 60:
        raise OptimizationError(tk("共同交易日不足 60 天，無法估計共變異數"))
    max_w = max(max_weight, 1 / n + 1e-6)  # 上限太小時無解，至少要能等權重

    rets = prices.pct_change().dropna()
    # 價格完全不變的商品波動為 0，共變異數矩陣無法求解（夏普值也沒有意義）
    if flat := [s for s in symbols if rets[s].std() < 1e-12]:
        raise OptimizationError(
            tr(
                "{symbols} 在這段期間的價格沒有變動，無法估計風險，請移除後再計算",
                symbols=", ".join(flat),
            )
        )
    mu = rets.mean().values * TRADING_DAYS
    cov = annual_covariance(prices)

    strategies: dict[str, tuple[str, np.ndarray]] = {
        "min_variance": (tr("最小變異"), min_variance(cov, max_w)),
        "max_sharpe": (tr("最大夏普"), max_sharpe(mu, cov, rf, max_w)),
        "risk_parity": (tr("風險平價"), risk_parity(cov, max_w)),
        "equal_weight": (tr("等權重"), np.full(n, 1 / n)),
    }
    if current_weights:
        cw = np.array([current_weights.get(s, 0.0) for s in symbols])
        if cw.sum() > 0:
            strategies = {"current": (tr("目前配置"), cw / cw.sum()), **strategies}

    front = frontier(mu, cov, max_w)
    # 依風險偏好從前緣上挑選：保守 = 最小變異；穩健 = 最大夏普；積極 = 前緣 80% 波動位置
    if front:
        vols = [p["vol"] for p in front]
        target_vol = vols[0] + 0.8 * (vols[-1] - vols[0])
        agg = min(front, key=lambda p: abs(p["vol"] - target_vol))
        strategies["aggressive"] = (tr("積極（前緣高報酬端）"), np.array(agg["weights"]))

    portfolios, curves = [], {}
    for key, (name, w) in strategies.items():
        equity, bt = backtest(rets, w)
        curves[key] = equity
        portfolios.append(
            {
                "key": key,
                "name": name,
                "weights": dict(zip(symbols, w.round(4).tolist(), strict=True)),
                "risk_contrib": dict(zip(symbols, risk_contributions(w, cov), strict=True)),
                **_stats(w, mu, cov, rf),
                **bt,
            }
        )

    curve_df = pd.DataFrame(curves)
    step = max(1, len(curve_df) // 250)  # 回測曲線抽樣，減少傳輸量
    sampled = curve_df.iloc[::step]
    if sampled.index[-1] != curve_df.index[-1]:
        sampled = pd.concat([sampled, curve_df.tail(1)])

    vol_assets = np.sqrt(np.diag(cov))
    corr = correlation(prices).fillna(0).round(3)
    return {
        "symbols": symbols,
        "observations": len(rets),
        "start": prices.index[0],
        "end": prices.index[-1],
        "max_weight": max_w,
        "assets": [
            {
                "symbol": s,
                "ret": float(mu[i]),
                "vol": float(vol_assets[i]),
                "sharpe": float((mu[i] - rf) / vol_assets[i]) if vol_assets[i] > 0 else None,
            }
            for i, s in enumerate(symbols)
        ],
        "frontier": [{"ret": p["ret"], "vol": p["vol"]} for p in front],
        "cloud": random_cloud(mu, cov, rf),
        "portfolios": portfolios,
        "backtest": [
            {"date": idx.isoformat(), **{k: round(float(v), 5) for k, v in row.items()}}
            for idx, row in sampled.iterrows()
        ],
        "correlation": {r: {c: float(corr.loc[r, c]) for c in symbols} for r in symbols},
        "correlation_days": correlation_days(symbols),
    }


def portfolio_advice(result: dict, total_value: float | None) -> list[str]:
    """根據最佳化結果與目前配置給出文字建議。"""
    tips: list[str] = []
    ports = {p["key"]: p for p in result["portfolios"]}
    cur, best = ports.get("current"), ports["max_sharpe"]
    syms = result["symbols"]

    if cur:
        w = cur["weights"]
        top_sym, top_w = max(w.items(), key=lambda kv: kv[1])
        hhi = sum(v * v for v in w.values())
        if top_w > 0.4:
            tips.append(
                tr(
                    "集中度偏高：{symbol} 占 {pct}，單一部位風險大，建議控制在 30~40% 以內。",
                    symbol=top_sym,
                    pct=f"{top_w * 100:.0f}%",
                )
            )
        eff = f"{1 / hhi:.1f}"
        tips.append(
            tr("有效持股數 {n} 檔（1/HHI），分散程度不足。", n=eff)
            if 1 / hhi < 3
            else tr("有效持股數 {n} 檔（1/HHI），分散程度尚可。", n=eff)
        )
        rc = cur["risk_contrib"]
        rc_sym, rc_v = max(rc.items(), key=lambda kv: kv[1])
        if rc_v > top_w + 0.1:
            tips.append(
                tr(
                    "{symbol} 權重 {weight} 卻貢獻 {risk} 的組合風險，是主要風險來源。",
                    symbol=rc_sym,
                    weight=f"{w[rc_sym] * 100:.0f}%",
                    risk=f"{rc_v * 100:.0f}%",
                )
            )
        if cur["sharpe"] is not None and best["sharpe"] is not None:
            gap = best["sharpe"] - cur["sharpe"]
            if gap > 0.2:
                tips.append(
                    tr(
                        "目前配置夏普值 {current}，低於最大夏普組合 {best}，"
                        "位於效率前緣下方，有改善空間。",
                        current=f"{cur['sharpe']:.2f}",
                        best=f"{best['sharpe']:.2f}",
                    )
                )
            else:
                tips.append(tr("目前配置已接近效率前緣，風險報酬效率良好。"))
        mv = ports["min_variance"]
        if cur["vol"] > mv["vol"] * 1.5:
            tips.append(
                tr(
                    "組合年化波動 {current}，最小變異組合僅 {min}；"
                    "若風險承受度較低，可往最小變異配置調整。",
                    current=f"{cur['vol'] * 100:.1f}%",
                    min=f"{mv['vol'] * 100:.1f}%",
                )
            )
        if total_value:
            moves = sorted(
                ((s, best["weights"][s] - w.get(s, 0)) for s in syms), key=lambda kv: kv[1]
            )
            sep = tr("、")
            sells = sep.join(f"{s} {d * 100:.0f}%" for s, d in moves if d < -0.05)
            buys = sep.join(f"{s} +{d * 100:.0f}%" for s, d in reversed(moves) if d > 0.05)
            if sells and buys:
                tips.append(
                    tr(
                        "若調整至最大夏普組合：減碼 {sells}；加碼 {buys}（實際執行請考慮交易成本與稅負）。",
                        sells=sells,
                        buys=buys,
                    )
                )
            elif sells:
                tips.append(
                    tr(
                        "若調整至最大夏普組合：減碼 {sells}（實際執行請考慮交易成本與稅負）。",
                        sells=sells,
                    )
                )
            elif buys:
                tips.append(
                    tr(
                        "若調整至最大夏普組合：加碼 {buys}（實際執行請考慮交易成本與稅負）。",
                        buys=buys,
                    )
                )

    corr = result["correlation"]
    pairs = [(a, b, corr[a][b]) for i, a in enumerate(syms) for b in syms[i + 1 :]]
    if pairs:
        avg = float(np.mean([c for _, _, c in pairs]))
        hi = [f"{a}/{b}({c:.2f})" for a, b, c in pairs if c > 0.85]
        tips.append(
            tr("資產間平均相關係數 {value}，分散效果有限。", value=f"{avg:.2f}")
            if avg > 0.7
            else tr("資產間平均相關係數 {value}，具分散效果。", value=f"{avg:.2f}")
        )
        if hi:
            tips.append(
                tr(
                    "高度相關的組合：{pairs}，可考慮保留其一並加入低相關資產（如債券、黃金）。",
                    pairs=tr("、").join(hi[:5]),
                )
            )
    tips.append(
        tr("預期報酬以歷史平均估計，對期間非常敏感；建議搭配較長期間（3~5 年）並設定單一資產上限。")
    )
    return tips
