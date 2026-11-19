"""綜合評價：趨勢、動能、風險、估值、情緒五大面向加權評分（0~100）。

設計原則：
- 每個面向先轉成 0~100 分，再依權重加權；缺資料的面向（例如 ETF 沒有分析師資料）
  會被排除並重新分配權重，避免用假資料評分。
- 依投資期間（短線 / 中期 / 長期）使用不同權重，給出不同建議。
- 產出可執行的參考數字：ATR 停損、1% 風險法則下的部位上限、支撐 / 壓力。
僅供學習參考，不構成投資建議。
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.services.analytics import TRADING_DAYS


def _clip(x: float, lo: float = 0, hi: float = 100) -> float:
    return float(min(hi, max(lo, x)))


def _lin(x: float, x0: float, x1: float) -> float:
    """把 x 從 [x0, x1] 線性映射到 [0, 100]（可反向）"""
    if x1 == x0:
        return 50.0
    return _clip((x - x0) / (x1 - x0) * 100)


@dataclass
class Factor:
    key: str
    name: str
    score: float | None
    comment: str
    details: list[str] = field(default_factory=list)


def trend_factor(ind: pd.DataFrame) -> Factor:
    last = ind.iloc[-1]
    close = ind["close"]
    sma200 = close.rolling(200).mean().iloc[-1] if len(close) >= 200 else np.nan
    pts, details = [], []

    def check(cond: bool | None, good: str, bad: str):
        if cond is None:
            return
        pts.append(100 if cond else 0)
        details.append(good if cond else bad)

    ok = pd.notna
    check(last.close > last.sma20 if ok(last.sma20) else None, "股價站上月線", "股價跌破月線")
    check(last.close > last.sma60 if ok(last.sma60) else None, "股價站上季線", "股價跌破季線")
    check(
        last.close > sma200 if ok(sma200) else None,
        "股價站上年線（長多）",
        "股價在年線之下（長空）",
    )
    check(
        last.sma20 > last.sma60 if ok(last.sma20) and ok(last.sma60) else None,
        "月線在季線之上（多頭排列）",
        "月線在季線之下（空頭排列）",
    )
    if ok(last.sma20) and len(ind) > 5 and ok(ind["sma20"].iloc[-6]):
        check(last.sma20 > ind["sma20"].iloc[-6], "月線上揚", "月線下彎")
    score = float(np.mean(pts)) if pts else None
    # ADX 調整：趨勢越明確，分數越往兩端推
    if score is not None and ok(last.adx14):
        strength = min(last.adx14, 50) / 50
        score = _clip(50 + (score - 50) * (0.6 + 0.4 * strength))
        details.append(f"ADX {last.adx14:.0f}：趨勢{'明確' if last.adx14 >= 25 else '不明顯'}")
    comment = "多頭格局" if (score or 0) >= 65 else "空頭格局" if (score or 0) <= 35 else "趨勢不明"
    return Factor("trend", "趨勢", score, comment, details)


def momentum_factor(ind: pd.DataFrame) -> Factor:
    last = ind.iloc[-1]
    close = ind["close"]
    parts, details = [], []
    ok = pd.notna
    if ok(last.rsi14):
        # 50~65 最健康；>75 過熱扣分；<30 偏弱但有反彈機會
        r = last.rsi14
        s = 85 if 50 <= r <= 65 else 70 if 65 < r <= 75 else 45 if r > 75 else _lin(r, 25, 50)
        parts.append(s)
        tag = "過熱" if r > 75 else "強勢" if r >= 50 else "偏弱" if r >= 30 else "超賣"
        details.append(f"RSI {r:.0f}（{tag}）")
    if ok(last.macd_hist):
        parts.append(75 if last.macd_hist > 0 else 25)
        details.append("MACD 柱狀體為正" if last.macd_hist > 0 else "MACD 柱狀體為負")
    if ok(last.k) and ok(last.d):
        s = 70 if last.k > last.d else 30
        if last.k > 85:
            s -= 10
        parts.append(s)
        details.append(f"KD：K {last.k:.0f} {'>' if last.k > last.d else '<'} D {last.d:.0f}")
    for days, label in ((63, "3 個月"), (126, "6 個月")):
        if len(close) > days:
            ret = close.iloc[-1] / close.iloc[-1 - days] - 1
            parts.append(_lin(ret, -0.2, 0.3))
            details.append(f"{label}報酬 {ret * 100:+.1f}%")
    score = float(np.mean(parts)) if parts else None
    comment = "動能強勁" if (score or 0) >= 65 else "動能疲弱" if (score or 0) <= 35 else "動能中性"
    return Factor("momentum", "動能", score, comment, details)


def risk_factor(close: pd.Series, risk_free: float) -> Factor:
    window = close.tail(TRADING_DAYS + 1)
    rets = window.pct_change().dropna()
    if len(rets) < 20:
        return Factor("risk", "風險", None, "資料不足")
    vol = rets.std(ddof=1) * np.sqrt(TRADING_DAYS)
    ann = (window.iloc[-1] / window.iloc[0]) ** (TRADING_DAYS / len(rets)) - 1
    sharpe = (ann - risk_free) / vol if vol > 0 else 0
    mdd = (window / window.cummax() - 1).min()
    s_vol = _lin(vol, 0.6, 0.1)  # 波動越低分數越高
    s_dd = _lin(mdd, -0.5, -0.05)
    s_sh = _lin(sharpe, -0.5, 1.5)
    score = 0.35 * s_vol + 0.3 * s_dd + 0.35 * s_sh
    details = [
        f"年化波動 {vol * 100:.1f}%",
        f"一年最大回撤 {mdd * 100:.1f}%",
        f"一年夏普值 {sharpe:.2f}",
    ]
    comment = "風險報酬佳" if score >= 65 else "風險偏高" if score <= 35 else "風險適中"
    return Factor("risk", "風險", float(score), comment, details)


def valuation_factor(exp: dict | None, last_close: float) -> Factor:
    if not exp:
        return Factor("valuation", "估值", None, "無分析師資料（ETF / 加密貨幣通常沒有）")
    parts, details = [], []
    target = exp.get("targetMeanPrice")
    if isinstance(target, (int, float)) and target > 0 and last_close > 0:
        upside = target / last_close - 1
        parts.append(_lin(upside, -0.15, 0.35))
        details.append(f"平均目標價 {target:.2f}，潛在空間 {upside * 100:+.1f}%")
    rec = exp.get("recommendationMean")
    if isinstance(rec, (int, float)):
        parts.append(_lin(rec, 4, 1.5))  # 1 強買 ~ 5 賣出
        details.append(f"分析師評等分數 {rec:.2f}（1 強買～5 賣出）")
    fpe, tpe = exp.get("forwardPE"), exp.get("trailingPE")
    if isinstance(fpe, (int, float)) and isinstance(tpe, (int, float)) and fpe > 0 and tpe > 0:
        growth = tpe / fpe - 1  # 預估本益比低於目前 → 預期獲利成長
        parts.append(_lin(growth, -0.1, 0.3))
        details.append(f"本益比 {tpe:.1f} → 預估 {fpe:.1f}（隱含獲利成長 {growth * 100:+.0f}%）")
        if fpe > 40:
            parts.append(30)
            details.append("預估本益比偏高，估值較貴")
    n = exp.get("numberOfAnalystOpinions")
    if isinstance(n, int) and n < 5:
        details.append(f"僅 {n} 位分析師覆蓋，參考性較低")
    if not parts:
        return Factor("valuation", "估值", None, "分析師資料不足")
    score = float(np.mean(parts))
    comment = (
        "估值具吸引力" if score >= 65 else "估值偏貴 / 看法保守" if score <= 35 else "估值合理"
    )
    return Factor("valuation", "估值", score, comment, details)


def sentiment_factor(scores: list[float]) -> Factor:
    if len(scores) < 3:
        return Factor("sentiment", "新聞情緒", None, f"近期新聞不足（{len(scores)} 則）")
    avg = float(np.mean(scores))
    pos = sum(s > 0.1 for s in scores)
    neg = sum(s < -0.1 for s in scores)
    score = _lin(avg, -0.5, 0.5)
    details = [f"近 14 天 {len(scores)} 則新聞，偏多 {pos}、偏空 {neg}", f"平均情緒 {avg:+.2f}"]
    comment = "輿論偏多" if score >= 60 else "輿論偏空" if score <= 40 else "輿論中性"
    return Factor("sentiment", "新聞情緒", score, comment, details)


# 不同投資期間的權重
HORIZON_WEIGHTS = {
    "short": {"trend": 0.25, "momentum": 0.45, "risk": 0.10, "valuation": 0.0, "sentiment": 0.20},
    "mid": {"trend": 0.30, "momentum": 0.20, "risk": 0.20, "valuation": 0.20, "sentiment": 0.10},
    "long": {"trend": 0.15, "momentum": 0.05, "risk": 0.40, "valuation": 0.40, "sentiment": 0.0},
}
HORIZON_LABEL = {
    "short": "短線（數日～數週）",
    "mid": "中期（1～6 個月）",
    "long": "長期（1 年以上）",
}


def weighted(factors: dict[str, Factor], weights: dict[str, float]) -> tuple[float, dict]:
    used = {k: w for k, w in weights.items() if w > 0 and factors[k].score is not None}
    total = sum(used.values())
    if total == 0:
        return 50.0, {}
    norm = {k: w / total for k, w in used.items()}
    return sum(factors[k].score * w for k, w in norm.items()), norm


def label(score: float) -> tuple[str, str]:
    if score >= 75:
        return "強烈偏多", "strong_bull"
    if score >= 60:
        return "偏多", "bull"
    if score > 40:
        return "中性", "neutral"
    if score > 25:
        return "偏空", "bear"
    return "強烈偏空", "strong_bear"


def horizon_advice(key: str, score: float, factors: dict[str, Factor]) -> str:
    lab, _ = label(score)
    f = factors
    if key == "short":
        if score >= 60:
            tip = "短線動能偏強，可順勢操作，但留意 RSI / KD 過熱時的回檔，嚴設停損。"
        elif score <= 40:
            tip = "短線動能偏弱，不宜追價；若要逢低布局，等待 KD 低檔黃金交叉或站回月線再進場。"
        else:
            tip = "短線方向不明，區間操作為宜，觀察能否突破近期壓力或跌破支撐。"
    elif key == "mid":
        if score >= 60:
            tip = "中期趨勢與基本面同步偏多，可分批布局，以季線作為中期防守。"
        elif score <= 40:
            tip = "中期結構偏弱，建議降低持股或觀望，待均線重新多頭排列。"
        else:
            tip = "中期多空交錯，建議維持中性部位，依季線方向調整。"
    else:
        val = f["valuation"].score
        risk = f["risk"].score
        if score >= 60:
            tip = "長期風險報酬比佳，適合定期定額或核心持有，並定期再平衡。"
        elif score <= 40:
            tip = "長期風險報酬比不理想，若持有應控制占比，避免單一部位過大。"
        else:
            tip = "長期條件普通，可作為衛星部位，搭配其他低相關資產分散風險。"
        if val is None:
            tip += "（缺少估值資料，長期評分主要依風險指標）"
        elif risk is not None and risk < 35:
            tip += "（波動與回撤偏大，需能承受較大起伏）"
    return f"{lab}｜{tip}"


def trade_plan(ind: pd.DataFrame, exp: dict | None) -> dict:
    last = ind.iloc[-1]
    close = float(last.close)
    atr = float(last.atr14) if pd.notna(last.atr14) else None
    plan: dict = {
        "close": close,
        "support_20d": float(ind["low"].tail(20).min()),
        "resistance_20d": float(ind["high"].tail(20).max()),
        "support_60d": float(ind["low"].tail(60).min()),
        "resistance_60d": float(ind["high"].tail(60).max()),
        "atr": atr,
        "atr_pct": atr / close if atr else None,
        "stop_loss": None,
        "stop_loss_pct": None,
        "max_position_pct": None,
        "target_price": None,
    }
    if atr:
        stop = close - 2 * atr
        risk_pct = (close - stop) / close
        plan["stop_loss"] = stop
        plan["stop_loss_pct"] = -risk_pct
        # 1% 風險法則：單筆最大虧損不超過總資金 1%
        plan["max_position_pct"] = min(1.0, 0.01 / risk_pct) if risk_pct > 0 else None
    if exp and isinstance(exp.get("targetMeanPrice"), (int, float)):
        plan["target_price"] = float(exp["targetMeanPrice"])
    return plan


def build_rating(
    ind: pd.DataFrame,
    risk_free: float,
    expectations: dict | None,
    news_scores: list[float],
) -> dict:
    close = ind["close"]
    factors = {
        f.key: f
        for f in (
            trend_factor(ind),
            momentum_factor(ind),
            risk_factor(close, risk_free),
            valuation_factor(expectations, float(close.iloc[-1])),
            sentiment_factor(news_scores),
        )
    }
    overall, weights = weighted(factors, HORIZON_WEIGHTS["mid"])
    lab, code = label(overall)

    horizons = []
    for key in ("short", "mid", "long"):
        s, _ = weighted(factors, HORIZON_WEIGHTS[key])
        horizons.append(
            {
                "key": key,
                "label": HORIZON_LABEL[key],
                "score": round(s, 1),
                "rating": label(s)[0],
                "advice": horizon_advice(key, s, factors),
            }
        )

    strengths = [
        f"{f.name}：{f.comment}" for f in factors.values() if f.score is not None and f.score >= 65
    ]
    risks = [
        f"{f.name}：{f.comment}" for f in factors.values() if f.score is not None and f.score <= 35
    ]
    last = ind.iloc[-1]
    if pd.notna(last.rsi14) and last.rsi14 > 75:
        risks.append("RSI 過熱，短線有回檔風險")
    if pd.notna(last.bias20) and abs(last.bias20) > 10:
        risks.append(f"20 日乖離 {last.bias20:+.1f}%，價格偏離均線較大")
    if pd.notna(last.atr14) and last.atr14 / last.close > 0.04:
        risks.append(f"日均波幅 {last.atr14 / last.close * 100:.1f}%，波動劇烈，宜降低部位")
    missing = [f.name for f in factors.values() if f.score is None]

    return {
        "score": round(overall, 1),
        "rating": lab,
        "rating_code": code,
        "factors": [
            {
                "key": f.key,
                "name": f.name,
                "score": None if f.score is None else round(f.score, 1),
                "weight": round(weights.get(f.key, 0), 3),
                "comment": f.comment,
                "details": f.details,
            }
            for f in factors.values()
        ],
        "horizons": horizons,
        "strengths": strengths,
        "risks": risks,
        "missing": missing,
        "plan": trade_plan(ind, expectations),
    }
