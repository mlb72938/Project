import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { type MarketOverview } from "../../api";
import { Segmented, useTabParam } from "../../components/motion";
import { t, tk } from "../../i18n";
import IndicatorTable from "./IndicatorTable";

type View = "rates" | "sectors";
const VIEWS: Array<[View, string]> = [["rates", tk("國債殖利率")], ["sectors", tk("類股表現")]];
const VIEW_KEYS = VIEWS.map(([k]) => k);
type Horizon = "change_1w" | "change_1m" | "change_3m" | "change_ytd";
const HORIZONS: Array<[Horizon, string]> = [
  ["change_1w", tk("1 週")],
  ["change_1m", tk("1 月")],
  ["change_3m", tk("3 月")],
  ["change_ytd", tk("今年")],
];

/** 美國市場：國債殖利率、類股 ETF 報酬 */
export default function UsTab({ ov }: { ov: MarketOverview }) {
  const [view, setView] = useTabParam(VIEW_KEYS, "rates", "view");
  const [horizon, setHorizon] = useState<Horizon>("change_1m");
  const rates = ov.indicators.filter((r) => r.category === "rate");
  const sectors = ov.indicators
    .filter((r) => r.category === "sector" && r[horizon] != null)
    .map((r) => ({ name: r.name, value: (r[horizon] as number) * 100 }))
    .sort((a, b) => b.value - a.value);

  return (
    <>
      <div className="sub-nav-row">
        <Segmented label={tk("美國市場的內容")} options={VIEWS} value={view} onChange={setView} />
      </div>
      {view === "rates" && (
        <>
          <h2>{t("美國國債殖利率（%）")}</h2>
          {rates.length > 0 ? <IndicatorTable rows={rates} /> : <p className="muted">{t("還沒有殖利率資料，等待系統下次更新。")}</p>}
          <p className="muted small-text">{t("美國財政部每個交易日公布一次（美東時間下午），是收盤殖利率，不是盤中報價。")}{t("變動以基點（bp）表示，1 bp = 0.01 個百分點。")}</p>
        </>
      )}
      {view === "sectors" && (
        <>
          <div className="title-row" style={{ marginTop: "1.5rem" }}>
            <h2 style={{ margin: 0 }}>{t("美股類股 ETF 報酬")}</h2>
            <div className="spacer" />
            <div className="segmented">
              {HORIZONS.map(([h, l]) => (
                <button key={h} className={h === horizon ? "active" : ""} onClick={() => setHorizon(h)}>{t(l)}</button>
              ))}
            </div>
          </div>
          {sectors.length === 0 ? <p className="muted">{t("還沒有類股 ETF 的報酬資料。")}</p> : (
            <>
              <div className="chart">
                <ResponsiveContainer width="100%" height={Math.max(240, sectors.length * 28)}>
                  <BarChart data={sectors} layout="vertical" margin={{ left: 20 }}>
                    <CartesianGrid stroke="var(--grid)" horizontal={false} />
                    <XAxis type="number" tickFormatter={(v) => `${v}%`} tick={{ fontSize: 12 }} />
                    <YAxis type="category" dataKey="name" width={80} tick={{ fontSize: 12 }} />
                    <Tooltip formatter={(v) => `${Number(v).toFixed(2)}%`} contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)" }} />
                    <Bar dataKey="value" name={t("報酬")}>
                      {sectors.map((s) => <Cell key={s.name} fill={s.value >= 0 ? "var(--up)" : "var(--down)"} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <p className="muted small-text">{t("資金輪動到哪些產業：報酬領先的類股通常代表資金流入。")}</p>
            </>
          )}
        </>
      )}
    </>
  );
}
