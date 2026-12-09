import { useEffect, useMemo, useState } from "react";
import { Bar, CartesianGrid, Cell, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type EtfFlows, type EtfHoldings, money, num, pct, signed, tone } from "../api";
import { SkeletonBlock } from "./motion";
import { t, tk, tn, translated } from "../i18n";

const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)" };
const SOURCE_LABEL: Record<string, string> = translated({ yuanta: tk("元大投信"), uni: tk("統一投信"), capital: tk("群益投信"), fubon: tk("富邦投信"), kgi: tk("凱基投信"), sinopac: tk("永豐投信") });
const STATUS: Record<string, [string, string]> = {
  new: [tk("新增"), "up"],
  removed: [tk("出清"), "down"],
  increased: [tk("加碼"), "up"],
  decreased: [tk("減碼"), "down"],
  unchanged: ["", ""],
};
const INCLUDE_ZERO: [(min: number) => number, (max: number) => number] = [
  (min) => Math.min(0, min),
  (max) => Math.max(0, max),
];
const COMPARE: Array<[number, string]> = [[1, tk("前 1 期")], [5, tk("前 5 期")], [20, tk("前 20 期")]];
// 後端以中文回傳持股單位
const UNIT_LABEL: Record<string, string> = translated({
  張: tk("張"), // i18n-ignore
  股: tk("股"), // i18n-ignore
  口: tk("口"), // i18n-ignore
  面額: tk("面額"), // i18n-ignore
});

/** 台股 ETF：每日申贖張數、完整持股張數與變化、產業配置變化 */
export default function TwEtfDetail({ symbol }: { symbol: string }) {
  const [compare, setCompare] = useState(1);
  const [changedOnly, setChangedOnly] = useState(false);
  const [holdings, setHoldings] = useState<EtfHoldings | null>(null);
  const [flows, setFlows] = useState<EtfFlows | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
    api.etfHoldings(symbol, compare).then(setHoldings).catch((e) => setError(e.message));
  }, [symbol, compare]);
  useEffect(() => {
    setFlows(null);
    api.etfFlows(symbol, 60).then(setFlows).catch(() => setFlows(null));
  }, [symbol]);

  const flowData = useMemo(() => {
    let cum = 0;
    return (flows?.points ?? []).map((p) => {
      cum += p.lots_change ?? 0;
      return { date: p.date.slice(5), lots: p.lots_change, cum, premium: p.premium_pct, gap: p.gap };
    });
  }, [flows]);

  const rows = (holdings?.rows ?? []).filter((r) => !changedOnly || (r.status && r.status !== "unchanged"));
  const stocks = holdings?.rows.filter((r) => r.kind === "stock") ?? [];
  const added = stocks.filter((r) => r.status === "increased" || r.status === "new").length;
  const cut = stocks.filter((r) => r.status === "decreased" || r.status === "removed").length;

  return (
    <div className="fade-in">
      <h2>{t("{symbol} 每日申贖張數", { symbol })}</h2>
      {!flows && <SkeletonBlock height={200} />}
      {flows && flows.points.length === 0 && (
        <p className="muted">{t("申贖紀錄從開始抓取那天起逐日累積（證交所只提供當天的單位數增減），收盤後就會出現第一筆。")}</p>
      )}
      {flows && flows.points.length > 0 && (
        <>
          <div className="metric-row">
            <span>{tn("已發行 {n} 張", { n: <b>{num(flows.units_lots, 0)}</b> })}</span>
            <span>{tn("近 5 日 {n} 張", { n: <b className={tone(flows.lots_5d)}>{signed(flows.lots_5d)}</b> })}</span>
            <span>{tn("近 20 日 {n} 張", { n: <b className={tone(flows.lots_20d)}>{signed(flows.lots_20d)}</b> })}</span>
          </div>
          <div className="chart">
            <ResponsiveContainer width="100%" height={240}>
              <ComposedChart data={flowData}>
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="date" minTickGap={30} tick={{ fontSize: 12 }} />
                {/* 只有一兩天資料時，座標軸仍從 0 起算，長條高度才看得出大小 */}
                <YAxis yAxisId="l" width={60} tick={{ fontSize: 12 }} domain={INCLUDE_ZERO} />
                <YAxis yAxisId="r" orientation="right" width={60} tick={{ fontSize: 12 }} domain={INCLUDE_ZERO} />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  formatter={(v, name) => [t("{n} 張", { n: signed(Number(v)) }), name === "lots" ? t("當日申贖") : t("累計")]}
                />
                <Bar yAxisId="l" dataKey="lots" name="lots">
                  {flowData.map((d) => <Cell key={d.date} fill={(d.lots ?? 0) >= 0 ? "var(--up)" : "var(--down)"} />)}
                </Bar>
                <Line yAxisId="r" dataKey="cum" name="cum" stroke="var(--c3)" dot={false} strokeWidth={2} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <p className="muted small-text">{t("正值為淨申購（發行單位增加）、負值為淨買回；1 張 = 1,000 單位。資料來源：證交所 MIS 已發行單位數增減。")}</p>
        </>
      )}

      <div className="title-row" style={{ marginTop: "1.5rem" }}>
        <h2 style={{ margin: 0 }}>{t("{symbol} 持股張數", { symbol })}</h2>
        <div className="spacer" />
        {holdings?.as_of && (
          <>
            <div className="segmented">
              {COMPARE.map(([n, l]) => (
                <button key={n} className={n === compare ? "active" : ""} onClick={() => setCompare(n)}>{t(l)}</button>
              ))}
            </div>
            <label className="muted small-text">
              <input type="checkbox" checked={changedOnly} onChange={(e) => setChangedOnly(e.target.checked)} /> {t("只看有變動")}
            </label>
          </>
        )}
      </div>
      {error && <p className="error">{error}</p>}
      {!holdings && !error && <SkeletonBlock height={240} />}
      {holdings && !holdings.as_of && (
        <p className="muted">{holdings.note || t("投信尚未公布持股")}{t("。")}{!holdings.supported && t("此 ETF 改用 Yahoo 的前十大持股比例。")}</p>
      )}
      {holdings?.as_of && (
        <>
          <p className="muted small-text">
            {t("持股日期 {date}", { date: holdings.as_of })}
            {holdings.base_as_of && holdings.base_as_of !== holdings.as_of && t("（與 {base} 比較：加碼或新增 {added} 檔、減碼或出清 {cut} 檔）", { base: holdings.base_as_of, added, cut })}
            {" · "}{t("來源：{source}", { source: SOURCE_LABEL[holdings.source] ?? holdings.source })}{holdings.basis === "pcf" && t("（由申購買回清單推算）")}
            {holdings.units_ratio != null && ` · ${t("期間單位數 {pct}%", { pct: signed((holdings.units_ratio - 1) * 100, 2) })}`}
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("代號")}</th><th>{t("名稱")}</th><th>{t("產業")}</th>
                  <th className="r">{t("持有數量")}</th><th className="r">{t("增減")}</th>
                  <th className="r" title={t("總增減扣除申贖帶來的增減，代表經理人實際買賣")}>{t("主動（經理人）")}</th>
                  <th className="r" title={t("前期張數 × 單位數變化率")}>{t("被動（申贖）")}</th>
                  <th className="r">{t("權重")}</th><th></th>
                </tr>
              </thead>
              <tbody className="stagger-rows">
                {rows.map((r) => {
                  const tw = r.unit === "張"; // i18n-ignore
                  const [label, cls] = STATUS[r.status ?? "unchanged"] ?? ["", ""];
                  return (
                    <tr key={r.code} className={r.status === "removed" ? "muted" : ""}>
                      <td className="mono">{r.code}</td>
                      <td>{r.name}</td>
                      <td className="muted small-text">{r.industry || (r.kind === "future" ? t("期貨") : r.kind === "bond" ? t("債券") : "")}</td>
                      <td className="r">{tw ? t("{n} 張", { n: num(r.lots, 0) }) : `${num(r.shares, 0)} ${UNIT_LABEL[r.unit] ?? r.unit}`}</td>
                      <td className={`r ${tone(r.change)}`}>{tw ? signed(r.change_lots) : signed(r.change)}</td>
                      <td className={`r ${tone(r.active_change)}`}>{tw ? signed(r.active_lots) : signed(r.active_change)}</td>
                      <td className="r muted">{tw ? signed(r.passive_lots) : signed(r.passive_change)}</td>
                      <td className="r">{pct(r.weight, 2)}</td>
                      <td>{label && <span className={`badge ${cls}`}>{t(label)}</span>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="muted small-text">
            {t("主動 = 總增減 − 被動；被動 = 前期張數 × 單位數變化率（申購買回帶來的增減）。被動式 ETF 的主動欄應接近 0。")}
            {" "}{holdings.aum != null ? t("權重以「張數 × 收盤價 ÷ 基金規模」換算（規模約 {aum}），不是投信公布的比例。", { aum: money(holdings.aum) }) : t("權重以「張數 × 收盤價 ÷ 基金規模」換算，不是投信公布的比例。")}
          </p>

          {holdings.industries.length > 0 && (
            <>
              <h2>{holdings.base_as_of && holdings.base_as_of !== holdings.as_of ? t("產業配置變化") : t("產業配置")}</h2>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>{t("產業")}</th><th className="r">{t("目前")}</th><th className="r">{t("前期")}</th><th className="r">{t("變化")}</th></tr></thead>
                  <tbody>
                    {holdings.industries.map((r) => (
                      <tr key={r.key}>
                        <td>{r.label}</td>
                        <td className="r">{pct(r.weight, 1)}</td>
                        <td className="r muted">{pct(r.prev_weight, 1)}</td>
                        <td className={`r ${tone(r.change)}`}>{r.change == null ? "—" : t("{n} 個百分點", { n: signed(r.change * 100, 1) })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="muted small-text">{t("以相同的最新收盤價計算兩期的股票部位配置，排除股價漲跌的影響，只反映張數的增減。")}</p>
            </>
          )}
        </>
      )}
    </div>
  );
}
