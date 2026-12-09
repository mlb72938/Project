"""評分回測校準：各面向分數對未來報酬有沒有預測力，並據此（保守地）調整權重。

每週由爬蟲執行一次（只讀資料庫中快取的行情，不連網）：
1. 對每檔非模擬資料、至少 300 個交易日的股票與 ETF，計算過去 WEEKS 週每週的
   技術面各面向分數（趨勢、動能、相對強弱、風險、合計）與台股產業趨勢分數。
2. 與未來 21、63 個交易日的報酬計算 IC
   （同一週內跨商品的 Spearman 排序相關，再對各週取平均，附 t 值）。
3. 寫入 rating_calibration；評分時讀取：
   - 某面向在兩個期間都顯著（|t| ≥ 2、至少 MIN_WEEKS 週、方向一致）才調整權重
     1 + 4 × 平均 IC，限制在 0.5～1.5 倍；
   - 合計分數沒有顯著正向預測力時，畫面標示「預測力未經驗證、僅供參考」。

限制：基本面、估值、情緒、籌碼沒有足夠的歷史快照，無法回測，權重維持不變。
重疊的未來報酬（每週取樣、看 63 天）會讓 t 值偏高，因此門檻取 2 而且要求兩個期間一致。
"""

import math
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crawler import tw_market
from app.i18n import tr
from app.models import Asset, PriceBar, RatingCalibration, TwSecurity
from app.services import analytics, rating, risk, sector

HORIZONS = (21, 63)
WEEKS = 104
MIN_BARS = 300
MIN_PER_WEEK = 5
MIN_WEEKS = 26
T_MIN = 2.0
TECH = ("trend", "momentum", "relative", "risk")
FACTORS = (*TECH, "industry", "score")


def _bars(db: Session, asset: Asset) -> pd.DataFrame:
    rows = db.execute(
        select(
            PriceBar.date,
            PriceBar.open,
            PriceBar.high,
            PriceBar.low,
            PriceBar.close,
            PriceBar.volume,
        )
        .where(PriceBar.asset_id == asset.id)
        .order_by(PriceBar.date)
    ).all()
    return pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"]).set_index(
        "date"
    )


def _index(db: Session, name: str) -> pd.Series:
    s = tw_market.index_series(db, name, 10_000)
    return pd.Series({d: c for d, c in s}, dtype=float)


def _industry_score(ind: pd.Series, mkt: pd.Series, day) -> float | None:
    ind, mkt = ind[ind.index <= day], mkt[mkt.index <= day]
    if len(ind) < 64 or len(mkt) < 64:
        return None

    def ret(s, n):
        return s.iloc[-1] / s.iloc[-1 - n] - 1

    t = sector.Trend("", "", ret(ind, 21), ret(ind, 63), ret(mkt, 21), ret(mkt, 63), "")
    return rating.industry_factor([(1.0, t)]).score


def collect(db: Session, weeks: int = WEEKS, min_bars: int = MIN_BARS) -> pd.DataFrame:
    """每檔商品每週一列：各面向分數與未來報酬"""
    rf = get_settings().risk_free_rate
    out = []
    assets = [
        a
        for a in db.scalars(select(Asset))
        if a.data_source != "demo" and a.asset_type in ("stock", "etf")
    ]
    bench_cache: dict[str, pd.Series | None] = {}
    mkt = _index(db, tw_market.MARKET_INDEX)
    for a in assets:
        df = _bars(db, a)
        if len(df) < min_bars:
            continue
        bsym = risk.default_benchmark(a.symbol)
        if bsym not in bench_cache:
            b = db.scalar(select(Asset).where(Asset.symbol == bsym))
            bench_cache[bsym] = _bars(db, b)["close"] if b else None
        ind = analytics.indicators(df)
        close = df["close"]
        code = sector.tw_code(a.symbol)
        sec = db.get(TwSecurity, code) if code else None
        entry = sector.TW_INDUSTRY.get(sec.industry_code) if sec else None
        ind_idx = _index(db, entry[2]) if entry and entry[2] else None
        for p in rating.score_history(ind, bench_cache[bsym], rf, weeks=weeks):
            i = close.index.get_loc(p["date"])
            row = {"symbol": a.symbol, "date": p["date"], "score": p["score"]}
            row.update(p.get("factors") or {})
            if ind_idx is not None and len(ind_idx):
                row["industry"] = _industry_score(ind_idx, mkt, p["date"])
            for h in HORIZONS:
                if i + h < len(close):
                    row[f"fwd_{h}"] = close.iloc[i + h] / close.iloc[i] - 1
            out.append(row)
    return pd.DataFrame(out)


def ic_stats(df: pd.DataFrame, col: str, h: int) -> dict:
    """跨商品 IC：每週至少 MIN_PER_WEEK 檔才計算，回傳平均、t 值、週數與樣本數"""
    f = f"fwd_{h}"
    if df.empty or col not in df or f not in df:
        return {"ic": None, "t_stat": None, "weeks": 0, "samples": 0, "pooled": None}
    d = df.dropna(subset=[col, f])
    if d.empty:
        return {"ic": None, "t_stat": None, "weeks": 0, "samples": 0, "pooled": None}
    # 依「日曆週」分組：各商品的取樣日落在一週的不同天（交易日數不同、台美假日不同），
    # 以日期分組會把同一週拆成好幾組，週數被高估（曾顯示 283 週，實際只有 104 週）
    week = pd.to_datetime(d["date"]).dt.isocalendar()
    d = d.assign(_week=week["year"].astype(str) + "-" + week["week"].astype(str).str.zfill(2))
    d = d.drop_duplicates(subset=["_week", "symbol"], keep="last")
    per_week = [
        g[col].rank().corr(g[f].rank())
        for _, g in d.groupby("_week")
        if len(g) >= MIN_PER_WEEK and g[col].nunique() > 1
    ]
    per_week = [x for x in per_week if not math.isnan(x)]
    pooled = d[col].rank().corr(d[f].rank()) if len(d) > 2 else None
    pooled = None if pooled is None or math.isnan(pooled) else float(pooled)
    if not per_week:
        return {"ic": None, "t_stat": None, "weeks": 0, "samples": len(d), "pooled": pooled}
    m = float(np.mean(per_week))
    sd = float(np.std(per_week, ddof=1)) if len(per_week) > 1 else 0.0
    t = m / (sd / math.sqrt(len(per_week))) if sd else None
    return {"ic": m, "t_stat": t, "weeks": len(per_week), "samples": len(d), "pooled": pooled}


def refresh(db: Session, weeks: int = WEEKS) -> int:
    df = collect(db, weeks)
    now = datetime.now(UTC)
    n_symbols = int(df["symbol"].nunique()) if not df.empty else 0
    for col in FACTORS:
        for h in HORIZONS:
            st = ic_stats(df, col, h)
            row = db.get(RatingCalibration, (col, h)) or RatingCalibration(factor=col, horizon=h)
            row.ic, row.t_stat = st["ic"], st["t_stat"]
            row.weeks, row.samples, row.symbols = st["weeks"], st["samples"], n_symbols
            row.computed_at = now
            db.add(row)
    db.commit()
    return n_symbols


def _significant(rows: dict[int, RatingCalibration]) -> float | None:
    """兩個期間都顯著且方向一致時回傳平均 IC"""
    if len(rows) < len(HORIZONS):
        return None
    ics = []
    for r in rows.values():
        if r.ic is None or r.t_stat is None or r.weeks < MIN_WEEKS or abs(r.t_stat) < T_MIN:
            return None
        ics.append(r.ic)
    if not (all(x > 0 for x in ics) or all(x < 0 for x in ics)):
        return None
    return float(np.mean(ics))


def summary(db: Session) -> dict | None:
    rows = list(db.scalars(select(RatingCalibration)))
    if not rows:
        return None
    by: dict[str, dict[int, RatingCalibration]] = {}
    for r in rows:
        by.setdefault(r.factor, {})[r.horizon] = r
    mult = {}
    for f in (*TECH, "industry"):
        ic = _significant(by.get(f, {}))
        if ic is not None:
            mult[f] = round(min(1.5, max(0.5, 1 + 4 * ic)), 2)
    score = by.get("score", {})
    s63 = score.get(63)
    reliable = _significant(score) is not None and (s63.ic or 0) > 0
    weeks = max((r.weeks for r in rows), default=0)
    symbols = max((r.symbols for r in rows), default=0)
    if reliable:
        note = tr("技術面分數在回測中對未來報酬有顯著的正向預測力，但過去的表現不保證未來。")
    elif weeks < MIN_WEEKS or symbols < MIN_PER_WEEK:
        note = tr(
            "回測樣本不足（{symbols} 檔、{weeks} 週；至少需 {min_symbols} 檔、{min_weeks} 週），"
            "預測力未經驗證，評分僅供參考。",
            symbols=symbols,
            weeks=weeks,
            min_symbols=MIN_PER_WEEK,
            min_weeks=MIN_WEEKS,
        )
    else:
        note = tr("回測中技術面分數對未來報酬沒有顯著的預測力，評分僅供參考。")
    return {
        "multipliers": mult,
        "factor_ic": {f: (by[f][63].ic if 63 in by.get(f, {}) else None) for f in by},
        "public": {
            "computed_at": max(r.computed_at for r in rows).isoformat(),
            "symbols": symbols,
            "weeks": weeks,
            "score_ic": {str(h): (score[h].ic if h in score else None) for h in HORIZONS},
            "score_t": {str(h): (score[h].t_stat if h in score else None) for h in HORIZONS},
            "reliable": reliable,
            "adjusted": mult,
            "note": note,
        },
    }
