"""評分回測：每週的技術面分數與產業趨勢分數，對未來報酬有沒有預測力。

讀取資料庫中已快取的行情（不連網、不寫入），排除模擬資料：

    cd backend && uv run python -m app.tools.rating_backtest --weeks 104

指標：
- IC：分數與未來報酬的 Spearman 排序相關（同一週內跨商品比較後取平均，附 t 值）
- 分組：分數 ≥ 60、40～60、≤ 40 三組的平均未來報酬與上漲比例

限制：基本面與估值沒有歷史快照（yfinance 只提供最新值），產業門檻本身無法回測；
這裡驗證的是技術面綜合分數、各技術面向（趨勢、動能、相對強弱、風險）與產業趨勢面向。
計算邏輯與爬蟲每週的自動校準相同（app/services/calibration.py）。
樣本少時結果只供參考，調整權重或門檻前應累積更多商品與期間。
"""

import argparse

import pandas as pd

from app.crawler import tw_market
from app.database import SessionLocal
from app.services import calibration

HORIZONS = calibration.HORIZONS


def collect(weeks: int, min_bars: int = calibration.MIN_BARS) -> pd.DataFrame:
    with SessionLocal() as db:
        return calibration.collect(db, weeks, min_bars)


def ic_table(df: pd.DataFrame, col: str) -> list[str]:
    lines = []
    for h in HORIZONS:
        st = calibration.ic_stats(df, col, h)
        if not st["samples"]:
            lines.append(f"  {h} 日：資料不足")
            continue
        pooled = f"{st['pooled']:+.3f}" if st["pooled"] is not None else "—"
        if st["ic"] is not None:
            t = f"{st['t_stat']:+.2f}" if st["t_stat"] is not None else "—"
            cs = f"跨商品 IC {st['ic']:+.3f}（t = {t}，{st['weeks']} 週）"
        else:
            cs = f"跨商品 IC：每週需至少 {calibration.MIN_PER_WEEK} 檔商品"
        lines.append(f"  {h} 日：整體 IC {pooled}；{cs}；樣本 {st['samples']}")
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
    for key, name in (
        ("trend", "趨勢"),
        ("momentum", "動能"),
        ("relative", "相對強弱"),
        ("risk", "風險"),
    ):
        print(f"\n{name}")
        print("\n".join(ic_table(df, key)))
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
