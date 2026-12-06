"""評分回測：每週的技術面分數與產業趨勢分數，對未來報酬有沒有預測力。

讀取資料庫中已快取的行情（不連網、不寫入），排除模擬資料：

    cd backend && uv run python -m app.tools.rating_backtest --weeks 104

指標：
- IC：分數與未來報酬的 Spearman 排序相關（同一週內跨商品比較後取平均，附 t 值）
- 分組：分數 ≥ 60、40～60、≤ 40 三組的平均未來報酬與上漲比例

限制：基本面與估值沒有歷史快照（yfinance 只提供最新值），產業門檻本身無法回測；
這裡驗證的是技術面綜合分數（趨勢、動能、相對強弱、風險）與產業趨勢面向。
樣本少時結果只供參考，調整權重或門檻前應累積更多商品與期間。
"""

import argparse
import math

import numpy as np
import pandas as pd
from sqlalchemy import select

from app.config import get_settings
from app.crawler import tw_market
from app.database import SessionLocal
from app.models import Asset, PriceBar, TwSecurity
from app.services import analytics, rating, risk, sector

HORIZONS = (21, 63)


def _bars(db, asset: Asset) -> pd.DataFrame:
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


def _index(db, name: str) -> pd.Series:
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


def collect(weeks: int, min_bars: int = 300) -> pd.DataFrame:
    rf = get_settings().risk_free_rate
    out = []
    with SessionLocal() as db:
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
                if ind_idx is not None and len(ind_idx):
                    row["industry"] = _industry_score(ind_idx, mkt, p["date"])
                for h in HORIZONS:
                    if i + h < len(close):
                        row[f"fwd_{h}"] = close.iloc[i + h] / close.iloc[i] - 1
                out.append(row)
    return pd.DataFrame(out)


def ic_table(df: pd.DataFrame, col: str) -> list[str]:
    lines = []
    for h in HORIZONS:
        f = f"fwd_{h}"
        d = df.dropna(subset=[col, f]) if f in df else pd.DataFrame()
        if d.empty:
            lines.append(f"  {h} 日：資料不足")
            continue
        per_date = [
            g[col].rank().corr(g[f].rank())
            for _, g in d.groupby("date")
            if len(g) >= 5 and g[col].nunique() > 1
        ]
        per_date = [x for x in per_date if not math.isnan(x)]
        pooled = d[col].rank().corr(d[f].rank())
        if per_date:
            m, sd = (
                float(np.mean(per_date)),
                float(np.std(per_date, ddof=1)) if len(per_date) > 1 else 0,
            )
            t = m / (sd / math.sqrt(len(per_date))) if sd else float("nan")
            cs = f"跨商品 IC {m:+.3f}（t = {t:+.2f}，{len(per_date)} 週）"
        else:
            cs = "跨商品 IC：每週需至少 5 檔商品"
        lines.append(f"  {h} 日：整體 IC {pooled:+.3f}；{cs}；樣本 {len(d)}")
    return lines


def buckets(df: pd.DataFrame, col: str) -> list[str]:
    lines = []
    for h in HORIZONS:
        f = f"fwd_{h}"
        d = df.dropna(subset=[col, f]) if f in df else pd.DataFrame()
        if d.empty:
            continue
        for label, mask in (
            ("≥ 60", d[col] >= 60),
            ("40～60", (d[col] > 40) & (d[col] < 60)),
            ("≤ 40", d[col] <= 40),
        ):
            g = d[mask]
            if len(g):
                lines.append(
                    f"  {h} 日｜分數 {label:5s}：平均報酬 {g[f].mean() * 100:+.2f}%，"
                    f"上漲比例 {(g[f] > 0).mean():.0%}（{len(g)} 筆）"
                )
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--weeks", type=int, default=104)
    args = ap.parse_args()
    df = collect(args.weeks)
    if df.empty:
        print("沒有可回測的真實行情（需要非模擬資料、至少 300 個交易日）")
        return
    span = f"{df['date'].min()} ～ {df['date'].max()}"
    print(f"商品 {df['symbol'].nunique()} 檔、{len(df)} 筆週資料（{span}）\n")
    print("技術面綜合分數")
    print("\n".join(ic_table(df, "score") + buckets(df, "score")))
    print("\n產業趨勢（台股，依 TWSE 產業類股指數）")
    if "industry" in df and df["industry"].notna().any():
        print("\n".join(ic_table(df, "industry") + buckets(df, "industry")))
    else:
        days = 0
        with SessionLocal() as db:
            days = len(tw_market.index_series(db, tw_market.MARKET_INDEX, 10_000))
        print(f"  產業指數歷史不足：目前 {days} 個交易日，至少需要 64 天加上回測期間")
        print("  （爬蟲每次回補 25 個交易日，約一天內補齊 3 個月）")


if __name__ == "__main__":
    main()
