"""綜合評價：趨勢、動能、相對強弱、風險、估值、基本面、情緒、產業趨勢、籌碼加權評分（0~100）。

設計原則：
- 每個面向先轉成 0~100 分，再依權重加權；缺資料的面向（例如 ETF 沒有分析師資料）
  會被排除並重新分配權重，避免用假資料評分。
- 依投資期間（短線 / 中期 / 長期）使用不同權重，給出不同建議。
- 依產業調整：基本面與估值門檻依產業不同（見 app/services/sector.py 的 SECTOR_PROFILES），
  例如金融業不看負債權益比；另以「產業趨勢」面向反映產業相對大盤的強弱，分數會隨產業輪動變化。
- 台股個股另有「籌碼」面向（三大法人買賣超占成交量、融資增減）。
- 回測校準：每週以快取的行情計算各面向分數對未來報酬的排序相關（IC，見 services/calibration.py）。
  只有樣本足夠且統計顯著（|t| ≥ 2、兩個期間方向一致）的面向才調整權重（0.5～1.5 倍），
  否則維持原權重，並在畫面上標示「預測力未經驗證、僅供參考」。
- 產出可執行的參考數字：ATR 停損、1% 風險法則下的部位上限、支撐 / 壓力。
僅供學習參考，不構成投資建議。
"""

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.i18n import tk, tr
from app.services.analytics import TRADING_DAYS
from app.services.sector import SECTOR_LABEL, SectorInfo, SectorProfile, Trend, profile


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
    check(
        last.close > last.sma20 if ok(last.sma20) else None,
        tr("股價站上月線"),
        tr("股價跌破月線"),
    )
    check(
        last.close > last.sma60 if ok(last.sma60) else None,
        tr("股價站上季線"),
        tr("股價跌破季線"),
    )
    check(
        last.close > sma200 if ok(sma200) else None,
        tr("股價站上年線（長多）"),
        tr("股價在年線之下（長空）"),
    )
    check(
        last.sma20 > last.sma60 if ok(last.sma20) and ok(last.sma60) else None,
        tr("月線在季線之上（多頭排列）"),
        tr("月線在季線之下（空頭排列）"),
    )
    if ok(last.sma20) and len(ind) > 5 and ok(ind["sma20"].iloc[-6]):
        check(last.sma20 > ind["sma20"].iloc[-6], tr("月線上揚"), tr("月線下彎"))
    score = float(np.mean(pts)) if pts else None
    # ADX 調整：趨勢越明確，分數越往兩端推
    if score is not None and ok(last.adx14):
        strength = min(last.adx14, 50) / 50
        score = _clip(50 + (score - 50) * (0.6 + 0.4 * strength))
        adx = f"{last.adx14:.0f}"
        details.append(
            tr("ADX {adx}：趨勢明確", adx=adx)
            if last.adx14 >= 25
            else tr("ADX {adx}：趨勢不明顯", adx=adx)
        )
    comment = (
        tr("多頭格局")
        if (score or 0) >= 65
        else tr("空頭格局")
        if (score or 0) <= 35
        else tr("趨勢不明")
    )
    return Factor("trend", tr("趨勢"), score, comment, details)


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
        tag = (
            tk("過熱")
            if r > 75
            else tk("強勢")
            if r >= 50
            else tk("偏弱")
            if r >= 30
            else tk("超賣")
        )
        details.append(tr("RSI {rsi}（{tag}）", rsi=f"{r:.0f}", tag=tr(tag)))
    if ok(last.macd_hist):
        parts.append(75 if last.macd_hist > 0 else 25)
        details.append(tr("MACD 柱狀體為正") if last.macd_hist > 0 else tr("MACD 柱狀體為負"))
    if ok(last.k) and ok(last.d):
        s = 70 if last.k > last.d else 30
        if last.k > 85:
            s -= 10
        parts.append(s)
        cmp = ">" if last.k > last.d else "<"
        details.append(f"KD: K {last.k:.0f} {cmp} D {last.d:.0f}")
    for days, months in ((63, 3), (126, 6)):
        if len(close) > days:
            ret = close.iloc[-1] / close.iloc[-1 - days] - 1
            parts.append(_lin(ret, -0.2, 0.3))
            details.append(tr("{n} 個月報酬 {ret}", n=months, ret=f"{ret * 100:+.1f}%"))
    score = float(np.mean(parts)) if parts else None
    comment = (
        tr("動能強勁")
        if (score or 0) >= 65
        else tr("動能疲弱")
        if (score or 0) <= 35
        else tr("動能中性")
    )
    return Factor("momentum", tr("動能"), score, comment, details)


def risk_factor(close: pd.Series, risk_free: float) -> Factor:
    window = close.tail(TRADING_DAYS + 1)
    rets = window.pct_change().dropna()
    if len(rets) < 20:
        return Factor("risk", tr("風險"), None, tr("資料不足"))
    vol = rets.std(ddof=1) * np.sqrt(TRADING_DAYS)
    ann = (window.iloc[-1] / window.iloc[0]) ** (TRADING_DAYS / len(rets)) - 1
    sharpe = (ann - risk_free) / vol if vol > 0 else 0
    mdd = (window / window.cummax() - 1).min()
    s_vol = _lin(vol, 0.6, 0.1)  # 波動越低分數越高
    s_dd = _lin(mdd, -0.5, -0.05)
    s_sh = _lin(sharpe, -0.5, 1.5)
    score = 0.35 * s_vol + 0.3 * s_dd + 0.35 * s_sh
    details = [
        tr("年化波動 {pct}", pct=f"{vol * 100:.1f}%"),
        tr("一年最大回撤 {pct}", pct=f"{mdd * 100:.1f}%"),
        tr("一年夏普值 {value}", value=f"{sharpe:.2f}"),
    ]
    comment = tr("風險報酬佳") if score >= 65 else tr("風險偏高") if score <= 35 else tr("風險適中")
    return Factor("risk", tr("風險"), float(score), comment, details)


def valuation_factor(
    exp: dict | None, last_close: float, prof: SectorProfile | None = None
) -> Factor:
    prof = prof or profile("default")
    if not exp:
        return Factor("valuation", tr("估值"), None, tr("無分析師資料（ETF / 加密貨幣通常沒有）"))
    parts, details = [], []
    target = exp.get("targetMeanPrice")
    if isinstance(target, (int, float)) and target > 0 and last_close > 0:
        upside = target / last_close - 1
        parts.append(_lin(upside, -0.15, 0.35))
        details.append(
            tr(
                "平均目標價 {target}，潛在空間 {upside}",
                target=f"{target:.2f}",
                upside=f"{upside * 100:+.1f}%",
            )
        )
    rec = exp.get("recommendationMean")
    if isinstance(rec, (int, float)):
        parts.append(_lin(rec, 4, 1.5))  # 1 強買 ~ 5 賣出
        details.append(tr("分析師評等分數 {value}（1 強買～5 賣出）", value=f"{rec:.2f}"))
    fpe, tpe = exp.get("forwardPE"), exp.get("trailingPE")
    if isinstance(fpe, (int, float)) and isinstance(tpe, (int, float)) and fpe > 0 and tpe > 0:
        growth = tpe / fpe - 1  # 預估本益比低於目前 → 預期獲利成長
        parts.append(_lin(growth, -0.1, 0.3))
        details.append(
            tr(
                "本益比 {pe} → 預估 {fpe}（隱含獲利成長 {growth}）",
                pe=f"{tpe:.1f}",
                fpe=f"{fpe:.1f}",
                growth=f"{growth * 100:+.0f}%",
            )
        )
        if fpe > prof.pe_expensive:
            parts.append(30)
            details.append(
                tr("預估本益比高於此產業的 {n} 倍，估值較貴", n=f"{prof.pe_expensive:.0f}")
            )
        if prof.cyclical and fpe < 10:
            details.append(tr("景氣循環產業：本益比偏低可能代表獲利處於高峰，宜搭配景氣位置判斷"))
    n = exp.get("numberOfAnalystOpinions")
    if isinstance(n, int) and n < 5:
        details.append(tr("僅 {n} 位分析師覆蓋，參考性較低", n=n))
    if not parts:
        return Factor("valuation", tr("估值"), None, tr("分析師資料不足"))
    score = float(np.mean(parts))
    comment = (
        tr("估值具吸引力")
        if score >= 65
        else tr("估值偏貴 / 看法保守")
        if score <= 35
        else tr("估值合理")
    )
    return Factor("valuation", tr("估值"), score, comment, details)


def sentiment_factor(scores: list[float]) -> Factor:
    if len(scores) < 3:
        return Factor(
            "sentiment", tr("新聞情緒"), None, tr("近期新聞不足（{n} 則）", n=len(scores))
        )
    avg = float(np.mean(scores))
    pos = sum(s > 0.1 for s in scores)
    neg = sum(s < -0.1 for s in scores)
    score = _lin(avg, -0.5, 0.5)
    details = [
        tr("近 14 天 {n} 則新聞，偏多 {pos}、偏空 {neg}", n=len(scores), pos=pos, neg=neg),
        tr("平均情緒 {value}", value=f"{avg:+.2f}"),
    ]
    comment = tr("輿論偏多") if score >= 60 else tr("輿論偏空") if score <= 40 else tr("輿論中性")
    return Factor("sentiment", tr("新聞情緒"), score, comment, details)


def relative_factor(close: pd.Series, bench: pd.Series | None, bench_name: str | None) -> Factor:
    if bench is None or len(bench) < 70:
        return Factor("relative", tr("相對強弱"), None, tr("無基準資料"))
    parts, details = [], []
    joined = pd.concat([close, bench], axis=1, join="inner").dropna()
    for days, label in ((63, tk("3 個月")), (126, tk("6 個月")), (252, tk("1 年"))):
        if len(joined) > days:
            a = joined.iloc[-1, 0] / joined.iloc[-1 - days, 0] - 1
            b = joined.iloc[-1, 1] / joined.iloc[-1 - days, 1] - 1
            parts.append(_lin(a - b, -0.25, 0.25))
            details.append(
                tr(
                    "{period}超額報酬 {pct}（vs {bench}）",
                    period=tr(label),
                    pct=f"{(a - b) * 100:+.1f}%",
                    bench=bench_name,
                )
            )
    if not parts:
        return Factor("relative", tr("相對強弱"), None, tr("資料不足"))
    score = float(np.mean(parts))
    comment = tr("強於大盤") if score >= 60 else tr("弱於大盤") if score <= 40 else tr("與大盤同步")
    return Factor("relative", tr("相對強弱"), score, comment, details)


def fundamental_factor(
    exp: dict | None, prof: SectorProfile | None = None, sector_label: str = ""
) -> Factor:
    prof = prof or profile("default")
    if not exp:
        return Factor(
            "fundamental", tr("基本面品質"), None, tr("無財務資料（ETF / 加密貨幣通常沒有）")
        )
    parts, details = [], []

    def use(key, label, band, fmt):
        v = exp.get(key)
        if band is None:
            return
        if isinstance(v, (int, float)):
            parts.append(_lin(v, *band))
            details.append(f"{tr(label)} {fmt(v)}")

    pct = lambda v: f"{v * 100:.1f}%"  # noqa: E731
    use("returnOnEquity", "ROE", prof.roe, pct)
    use("profitMargins", tk("淨利率"), prof.margin, pct)
    use("revenueGrowth", tk("營收成長"), prof.revenue_growth, pct)
    use("earningsGrowth", tk("盈餘成長"), prof.earnings_growth, pct)
    use("debtToEquity", tk("負債權益比"), prof.debt_to_equity, lambda v: f"{v:.0f}%")  # 越低越好
    use("currentRatio", tk("流動比率"), prof.current_ratio, lambda v: f"{v:.2f}")
    fcf = exp.get("freeCashflow")
    if isinstance(fcf, (int, float)):
        parts.append(80 if fcf > 0 else 20)
        details.append(tr("自由現金流為正") if fcf > 0 else tr("自由現金流為負"))
    if len(parts) < 2:
        return Factor("fundamental", tr("基本面品質"), None, tr("財務資料不足"))
    if sector_label:
        details.append(tr("依「{sector}」產業門檻評分", sector=tr(sector_label)))
    details += [tr(n) for n in prof.notes]
    score = float(np.mean(parts))
    comment = tr("體質優良") if score >= 65 else tr("體質偏弱") if score <= 35 else tr("體質普通")
    return Factor("fundamental", tr("基本面品質"), score, comment, details)


def industry_factor(trends: list[tuple[float, Trend]] | None) -> Factor:
    """產業相對大盤的強弱：近 1 個月占 40%、近 3 個月占 60%；ETF 依產業曝險加權。"""
    if not trends:
        return Factor("industry", tr("產業趨勢"), None, tr("無產業趨勢資料"))
    scored, details = [], []
    for w, t in sorted(trends, key=lambda x: -x[0]):
        parts = []
        if t.ret_1m is not None and t.market_1m is not None:
            parts.append((0.4, _lin(t.ret_1m - t.market_1m, -0.06, 0.06)))
        if t.ret_3m is not None and t.market_3m is not None:
            parts.append((0.6, _lin(t.ret_3m - t.market_3m, -0.12, 0.12)))
        if not parts:
            continue
        scored.append((w, sum(a * b for a, b in parts) / sum(a for a, _ in parts)))
        if len(details) < 4:
            long = t.ret_3m is not None and t.market_3m is not None
            r, m = (t.ret_3m, t.market_3m) if long else (t.ret_1m, t.market_1m)
            share = tr("（占 {pct}）", pct=f"{w:.0%}") if len(trends) > 1 else ""
            details.append(
                tr(
                    "{label}{share}：{index} 近 {n} 個月 {ret}，{bench} {bench_ret}",
                    label=tr(t.label),
                    share=share,
                    index=tr(t.name),
                    n=3 if long else 1,
                    ret=f"{r * 100:+.1f}%",
                    bench=tr(t.benchmark),
                    bench_ret=f"{m * 100:+.1f}%",
                )
            )
    if not scored:
        return Factor("industry", tr("產業趨勢"), None, tr("產業指數資料不足"))
    total = sum(w for w, _ in scored)
    score = sum(w * s for w, s in scored) / total
    comment = (
        tr("產業強於大盤")
        if score >= 60
        else tr("產業弱於大盤")
        if score <= 40
        else tr("產業與大盤同步")
    )
    return Factor("industry", tr("產業趨勢"), float(score), comment, details)


def chips_factor(summary, volume_20d: float | None) -> Factor:
    """台股籌碼：近 20 日三大法人淨買超占成交量（70%）、融資餘額變化（30%，散戶融資大增偏負面）。

    summary 為 services.chips.Summary；volume_20d 為近 20 日成交股數合計。
    """
    if summary is None or summary.total_lots is None or not volume_20d:
        return Factor("chips", tr("籌碼"), None, tr("無籌碼資料"))
    ratio = summary.total_lots * 1000 / volume_20d
    parts = [(0.7, _lin(ratio, -0.08, 0.08))]
    kw = {
        "days": summary.days,
        "lots": f"{abs(summary.total_lots):,.0f}",
        "pct": f"{ratio * 100:+.1f}%",
    }
    details = [
        tr("三大法人近 {days} 日買超 {lots} 張（占成交量 {pct}）", **kw)
        if summary.total_lots >= 0
        else tr("三大法人近 {days} 日賣超 {lots} 張（占成交量 {pct}）", **kw)
    ]
    if summary.foreign_lots is not None:
        details.append(
            tr(
                "外資 {foreign} 張、投信 {trust} 張",
                foreign=f"{summary.foreign_lots:+,.0f}",
                trust=f"{summary.trust_lots or 0:+,.0f}",
            )
        )
    for who, n in ((tk("外資"), summary.foreign_streak), (tk("投信"), summary.trust_streak)):
        if abs(n) >= 3:
            details.append(
                tr("{who}連續 {n} 日買超", who=tr(who), n=abs(n))
                if n > 0
                else tr("{who}連續 {n} 日賣超", who=tr(who), n=abs(n))
            )
    if summary.margin_change_pct is not None:
        parts.append((0.3, _lin(-summary.margin_change_pct, -0.15, 0.15)))
        details.append(
            tr(
                "融資餘額近 {days} 日 {pct}",
                days=summary.days,
                pct=f"{summary.margin_change_pct * 100:+.1f}%",
            )
        )
    score = sum(w * x for w, x in parts) / sum(w for w, _ in parts)
    comment = tr("法人偏多") if score >= 60 else tr("法人偏空") if score <= 40 else tr("籌碼中性")
    return Factor("chips", tr("籌碼"), float(score), comment, details)


# 不同投資期間的權重（各期間合計 1）
HORIZON_WEIGHTS = {
    "short": {
        "trend": 0.18,
        "momentum": 0.27,
        "relative": 0.13,
        "risk": 0.09,
        "valuation": 0.0,
        "fundamental": 0.0,
        "sentiment": 0.13,
        "industry": 0.10,
        "chips": 0.10,
    },
    "mid": {
        "trend": 0.18,
        "momentum": 0.11,
        "relative": 0.13,
        "risk": 0.14,
        "valuation": 0.14,
        "fundamental": 0.09,
        "sentiment": 0.05,
        "industry": 0.10,
        "chips": 0.06,
    },
    "long": {
        "trend": 0.09,
        "momentum": 0.0,
        "relative": 0.10,
        "risk": 0.24,
        "valuation": 0.24,
        "fundamental": 0.28,
        "sentiment": 0.0,
        "industry": 0.05,
        "chips": 0.0,
    },
}
HORIZON_LABEL = {
    "short": tk("短線（數日～數週）"),
    "mid": tk("中期（1～6 個月）"),
    "long": tk("長期（1 年以上）"),
}


def weighted(
    factors: dict[str, Factor], weights: dict[str, float], mult: dict[str, float] | None = None
) -> tuple[float, dict]:
    """加權平均；mult 為回測校準的權重倍數（沒有校準時為 1）"""
    mult = mult or {}
    used = {
        k: w * mult.get(k, 1.0)
        for k, w in weights.items()
        if w > 0 and factors[k].score is not None
    }
    total = sum(used.values())
    if total == 0:
        return 50.0, {}
    norm = {k: w / total for k, w in used.items()}
    return sum(factors[k].score * w for k, w in norm.items()), norm


def label(score: float) -> tuple[str, str]:
    if score >= 75:
        return tr("強烈偏多"), "strong_bull"
    if score >= 60:
        return tr("偏多"), "bull"
    if score > 40:
        return tr("中性"), "neutral"
    if score > 25:
        return tr("偏空"), "bear"
    return tr("強烈偏空"), "strong_bear"


def horizon_advice(key: str, score: float, factors: dict[str, Factor]) -> str:
    lab, _ = label(score)
    f = factors
    if key == "short":
        if score >= 60:
            tip = tr("短線動能偏強，可順勢操作，但留意 RSI / KD 過熱時的回檔，嚴設停損。")
        elif score <= 40:
            tip = tr("短線動能偏弱，不宜追價；若要逢低布局，等待 KD 低檔黃金交叉或站回月線再進場。")
        else:
            tip = tr("短線方向不明，區間操作為宜，觀察能否突破近期壓力或跌破支撐。")
    elif key == "mid":
        if score >= 60:
            tip = tr("中期趨勢與基本面同步偏多，可分批布局，以季線作為中期防守。")
        elif score <= 40:
            tip = tr("中期結構偏弱，建議降低持股或觀望，待均線重新多頭排列。")
        else:
            tip = tr("中期多空交錯，建議維持中性部位，依季線方向調整。")
    else:
        val = f["valuation"].score
        risk = f["risk"].score
        if score >= 60:
            tip = tr("長期風險報酬比佳，適合定期定額或核心持有，並定期再平衡。")
        elif score <= 40:
            tip = tr("長期風險報酬比不理想，若持有應控制占比，避免單一部位過大。")
        else:
            tip = tr("長期條件普通，可作為衛星部位，搭配其他低相關資產分散風險。")
        if val is None:
            tip += tr("（缺少估值資料，長期評分主要依風險指標）")
        elif risk is not None and risk < 35:
            tip += tr("（波動與回撤偏大，需能承受較大起伏）")
    return tr("{rating}｜{tip}", rating=lab, tip=tip)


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


# ---------------------------------------------------------------- 進階：信心、情境、適合度、檢查清單、歷史
PROFILE = {
    "conservative": {"label": tk("保守型"), "max_rr": 2, "cap": 0.05},
    "balanced": {"label": tk("穩健型"), "max_rr": 4, "cap": 0.10},
    "aggressive": {"label": tk("積極型"), "max_rr": 5, "cap": 0.20},
}


def confidence(factors: dict[str, Factor]) -> dict:
    scores = [f.score for f in factors.values() if f.score is not None]
    coverage = len(scores) / len(factors)
    spread = float(np.std(scores)) if len(scores) > 1 else 0.0
    # 資料越完整、各面向越一致，信心越高
    value = _clip(coverage * 100 - max(0, spread - 15) * 1.5)
    code = "high" if value >= 70 else "medium" if value >= 45 else "low"
    level = tr({"high": tk("高"), "medium": tk("中"), "low": tk("低")}[code])
    notes = [tr("{n}/{total} 個面向有資料", n=len(scores), total=len(factors))]
    notes.append(tr("各面向看法分歧") if spread > 25 else tr("各面向看法大致一致"))
    return {"value": round(value, 1), "level": level, "level_code": code, "notes": notes}


def scenarios(close: pd.Series) -> list[dict]:
    """以近一年波動做 ±1σ 價格區間，並統計全部歷史同長度期間的上漲機率。"""
    rets = np.log(close).diff().dropna()
    sigma = float(rets.tail(252).std(ddof=1)) if len(rets) > 20 else 0.0
    last = float(close.iloc[-1])
    out = []
    for days, label in ((21, tk("1 個月")), (63, tk("3 個月")), (252, tk("1 年"))):
        band = sigma * np.sqrt(days)
        hist = (close.shift(-days) / close - 1).dropna()
        out.append(
            {
                "horizon": tr(label),
                "bear": last * float(np.exp(-band)),
                "base": last,
                "bull": last * float(np.exp(band)),
                "band_pct": float(np.exp(band) - 1),
                "prob_up": float((hist > 0).mean()) if len(hist) >= 20 else None,
                "median_return": float(hist.median()) if len(hist) >= 20 else None,
                "samples": int(len(hist)),
            }
        )
    return out


def suitability(profile_key: str, vol_1y: float | None, plan: dict) -> dict:
    from app.services.risk import risk_grade

    prof = PROFILE.get(profile_key, PROFILE["balanced"])
    name = tr(prof["label"])
    if vol_1y is None:
        return {
            "profile": name,
            "rr": None,
            "suitable": None,
            "max_weight": prof["cap"],
            "message": tr("資料不足，無法判斷風險等級。"),
        }
    rr, level = risk_grade(vol_1y)
    rr_n = int(rr[2])
    suitable = rr_n <= prof["max_rr"]
    atr_cap = plan.get("max_position_pct") or 1.0
    cap = min(prof["cap"], atr_cap) if suitable else min(prof["cap"] / 2, atr_cap)
    kw = {"rr": rr, "level": level, "profile": name, "cap": f"{cap * 100:.0f}%"}
    msg = (
        tr("{rr}（{level}）在{profile}可承受範圍內，建議單一部位不超過 {cap}。", **kw)
        if suitable
        else tr(
            "{rr}（{level}）高於{profile}建議的 RR{max_rr}，若仍要持有，部位宜降到 {cap} 以下。",
            max_rr=prof["max_rr"],
            **kw,
        )
    )
    return {
        "profile": name,
        "rr": rr,
        "suitable": suitable,
        "max_weight": cap,
        "message": msg,
    }


def checklist(ind: pd.DataFrame, factors: dict[str, Factor], plan: dict) -> dict:
    last = ind.iloc[-1]
    ok = pd.notna

    def item(label, cond):
        return {"label": label, "ok": None if cond is None else bool(cond)}

    upside = None
    if plan.get("target_price"):
        upside = plan["target_price"] / plan["close"] - 1
    rel = factors["relative"].score
    entry = [
        item(tr("股價站上季線（SMA60）"), last.close > last.sma60 if ok(last.sma60) else None),
        item(
            tr("月線在季線之上"),
            last.sma20 > last.sma60 if ok(last.sma20) and ok(last.sma60) else None,
        ),
        item(tr("MACD 柱狀體為正"), last.macd_hist > 0 if ok(last.macd_hist) else None),
        item(
            tr("RSI 介於 40～70（不過熱也不弱）"),
            40 <= last.rsi14 <= 70 if ok(last.rsi14) else None,
        ),
        item(tr("強於大盤"), rel >= 50 if rel is not None else None),
        item(tr("分析師目標價高於現價"), upside > 0 if upside is not None else None),
    ]
    exit_ = [
        item(
            tr("跌破 ATR 停損價 {price}", price=f"{plan['stop_loss']:.2f}")
            if plan.get("stop_loss")
            else tr("跌破停損價"),
            last.close < plan["stop_loss"] if plan.get("stop_loss") else None,
        ),
        item(tr("跌破季線"), last.close < last.sma60 if ok(last.sma60) else None),
        item(tr("RSI 高於 80（過熱）"), last.rsi14 > 80 if ok(last.rsi14) else None),
        item(
            tr("KD 高檔死亡交叉"),
            (last.k < last.d and last.k > 80) if ok(last.k) and ok(last.d) else None,
        ),
    ]
    passed = sum(1 for e in entry if e["ok"])
    known = sum(1 for e in entry if e["ok"] is not None)
    triggered = [e["label"] for e in exit_ if e["ok"]]
    return {
        "entry": entry,
        "exit": exit_,
        "entry_passed": passed,
        "entry_known": known,
        "exit_triggered": triggered,
    }


def score_history(
    ind: pd.DataFrame, bench: pd.Series | None, risk_free: float, weeks: int = 52
) -> list[dict]:
    """過去一年每週的技術面分數（趨勢＋動能＋相對強弱＋風險；估值、情緒無歷史資料）"""
    out = []
    n = len(ind)
    step = 5
    for end in range(max(200, n - weeks * step), n + 1, step):
        sl = ind.iloc[:end]
        close = sl["close"]
        b = bench.loc[bench.index <= close.index[-1]] if bench is not None else None
        fs = {
            f.key: f
            for f in (
                trend_factor(sl),
                momentum_factor(sl),
                risk_factor(close, risk_free),
                relative_factor(close, b, ""),
            )
        }
        w = {"trend": 0.3, "momentum": 0.3, "relative": 0.2, "risk": 0.2}
        used = {k: v for k, v in w.items() if fs[k].score is not None}
        if not used:
            continue
        tot = sum(used.values())
        score = sum(fs[k].score * v / tot for k, v in used.items())
        out.append(
            {
                "date": close.index[-1],
                "score": round(score, 1),
                "close": float(close.iloc[-1]),
                # 各面向分數（回測校準用）
                "factors": {k: f.score for k, f in fs.items() if f.score is not None},
            }
        )
    return out


# 評分走勢只取決於價格序列（每天收盤才變），約占綜合評價 90% 的計算時間（高壓測試量測），
# 以「代號＋最後一根 K 棒＋基準最後日期」為鍵快取在行程內
_HISTORY_CACHE: OrderedDict = OrderedDict()
_HISTORY_MAX = 512
_HISTORY_LOCK = threading.Lock()


def cached_score_history(
    key: tuple | None, ind: pd.DataFrame, bench: pd.Series | None, risk_free: float
) -> list[dict]:
    if key is None:
        return score_history(ind, bench, risk_free)
    key = (*key, risk_free)
    with _HISTORY_LOCK:
        if key in _HISTORY_CACHE:
            _HISTORY_CACHE.move_to_end(key)
            return _HISTORY_CACHE[key]
    value = score_history(ind, bench, risk_free)
    with _HISTORY_LOCK:
        _HISTORY_CACHE[key] = value
        while len(_HISTORY_CACHE) > _HISTORY_MAX:
            _HISTORY_CACHE.popitem(last=False)
    return value


def build_rating(
    ind: pd.DataFrame,
    risk_free: float,
    expectations: dict | None,
    news_scores: list[float],
    bench: pd.Series | None = None,
    bench_name: str | None = None,
    risk_profile: str = "balanced",
    sector: SectorInfo | None = None,
    trends: list[tuple[float, Trend]] | None = None,
    history_key: tuple | None = None,
    chips: Factor | None = None,
    calibration: dict | None = None,
) -> dict:
    """calibration 來自 services.calibration.summary()：權重倍數與回測預測力"""
    close = ind["close"]
    mult = (calibration or {}).get("multipliers") or {}
    prof = profile(sector.key) if sector and sector.key else profile("default")
    sector_label = sector.label if sector and sector.key else ""
    factors = {
        f.key: f
        for f in (
            trend_factor(ind),
            momentum_factor(ind),
            relative_factor(close, bench, bench_name),
            risk_factor(close, risk_free),
            valuation_factor(expectations, float(close.iloc[-1]), prof),
            fundamental_factor(expectations, prof, sector_label),
            sentiment_factor(news_scores),
            industry_factor(trends),
            chips or Factor("chips", tr("籌碼"), None, tr("僅台股個股提供籌碼資料")),
        )
    }
    overall, weights = weighted(factors, HORIZON_WEIGHTS["mid"], mult)
    lab, code = label(overall)

    horizons = []
    for key in ("short", "mid", "long"):
        sc, _ = weighted(factors, HORIZON_WEIGHTS[key], mult)
        horizons.append(
            {
                "key": key,
                "label": tr(HORIZON_LABEL[key]),
                "score": round(sc, 1),
                "rating": label(sc)[0],
                "advice": horizon_advice(key, sc, factors),
            }
        )

    def point(f: Factor) -> str:
        return tr("{name}：{comment}", name=f.name, comment=f.comment)

    strengths = [point(f) for f in factors.values() if f.score is not None and f.score >= 65]
    risks = [point(f) for f in factors.values() if f.score is not None and f.score <= 35]
    last = ind.iloc[-1]
    if pd.notna(last.rsi14) and last.rsi14 > 75:
        risks.append(tr("RSI 過熱，短線有回檔風險"))
    if pd.notna(last.bias20) and abs(last.bias20) > 10:
        risks.append(tr("20 日乖離 {pct}，價格偏離均線較大", pct=f"{last.bias20:+.1f}%"))
    if pd.notna(last.atr14) and last.atr14 / last.close > 0.04:
        risks.append(
            tr(
                "日均波幅 {pct}，波動劇烈，宜降低部位",
                pct=f"{last.atr14 / last.close * 100:.1f}%",
            )
        )
    missing = [f.name for f in factors.values() if f.score is None]

    plan = trade_plan(ind, expectations)
    rets = close.pct_change().dropna().tail(252)
    vol_1y = float(rets.std(ddof=1) * np.sqrt(TRADING_DAYS)) if len(rets) > 20 else None

    return {
        "score": round(overall, 1),
        "rating": lab,
        "rating_code": code,
        "confidence": confidence(factors),
        "factors": [
            {
                "key": f.key,
                "name": f.name,
                "score": None if f.score is None else round(f.score, 1),
                "weight": round(weights.get(f.key, 0), 3),
                "comment": f.comment,
                "details": f.details,
                "ic": ((calibration or {}).get("factor_ic") or {}).get(f.key),
                "multiplier": mult.get(f.key, 1.0),
            }
            for f in factors.values()
        ],
        "horizons": horizons,
        "strengths": strengths,
        "risks": risks,
        "missing": missing,
        "plan": plan,
        "scenarios": scenarios(close),
        "suitability": suitability(risk_profile, vol_1y, plan),
        "checklist": checklist(ind, factors, plan),
        "history": cached_score_history(history_key, ind, bench, risk_free),
        "calibration": (calibration or {}).get("public"),
        "sector": (
            {
                "key": sector.key,
                "label": tr(sector.label),
                "profile": tr(SECTOR_LABEL.get(sector.key, SECTOR_LABEL["default"]))
                if sector.key
                else "",
                "source": sector.source,
            }
            if sector and (sector.key or sector.label)
            else None
        ),
    }
