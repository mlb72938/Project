import { FormEvent, useEffect, useState } from "react";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { Link } from "react-router-dom";
import { api, type DividendEvent, type Lookthrough, type PortfolioSummary, num, pct, tone } from "../api";
import { AnimatedNumber, GrowBar, SkeletonCards, Tabs, useTabParam } from "../components/motion";
import { DividendTable } from "../components/TwMarket";
import { t, tk, tn } from "../i18n";

const COLORS = ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)", "var(--c5)", "var(--c6)", "var(--c7)", "var(--c8)"];

type View = "holdings" | "lookthrough" | "dividends";
const VIEWS: Array<[View, string]> = [
  ["holdings", tk("持倉")],
  ["lookthrough", tk("穿透分析")],
  ["dividends", tk("除權息")],
];
const VIEW_KEYS = VIEWS.map(([k]) => k);
// 穿透分析中直接持股的來源名稱（後端回傳中文）
const DIRECT = tk("直接持有");

export default function Portfolio() {
  const [data, setData] = useState<PortfolioSummary | null>(null);
  const [form, setForm] = useState({ symbol: "", quantity: "", avg_cost: "", note: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [view, setView] = useTabParam(VIEW_KEYS, "holdings");

  const [lt, setLt] = useState<Lookthrough | null>(null);
  const [dividends, setDividends] = useState<DividendEvent[]>([]);
  const load = () => {
    api.lookthrough().then(setLt).catch(() => setLt(null));
    api.portfolioDividends().then(setDividends).catch(() => setDividends([]));
    return api.portfolio().then(setData).catch((e) => setError(e.message));
  };
  useEffect(() => {
    load();
  }, []);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await fn();
      await load();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const onAdd = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await run(() =>
      api.addHolding(form.symbol.trim(), Number(form.quantity), Number(form.avg_cost), form.note),
    );
    if (ok) setForm({ symbol: "", quantity: "", avg_cost: "", note: "" });
  };

  // 同一商品的多筆持倉合併顯示在圓餅圖
  const pie = Object.entries(
    (data?.holdings ?? []).reduce<Record<string, number>>((acc, h) => {
      if (h.market_value_base) acc[h.symbol] = (acc[h.symbol] ?? 0) + h.market_value_base;
      return acc;
    }, {}),
  ).map(([name, value]) => ({ name, value }));

  return (
    <section>
      <div className="title-row">
        <h1>{t("投資組合")}</h1>
        <div className="spacer" />
        <Link className="btn-link" to="/allocation">{t("效率前緣 / 最佳配置 →")}</Link>
      </div>
      {error && <p className="error">{error}</p>}
      {!data && !error && <SkeletonCards count={6} />}
      {data && (
        <>
          <p className="muted small-text">
            {tn("金額以 {currency} 計算", { currency: <b>{data.base_currency}</b> })}
            {Object.keys(data.fx_rates).length > 0 && t("（匯率：{rates}）", { rates: Object.entries(data.fx_rates).map(([c, r]) => `1 ${c} = ${num(r, 4)} ${data.base_currency}`).join(t("、")) })}
            {t("，可在「設定」變更基準幣別。成本以目前匯率換算，損益不含匯率變化。")}
          </p>
          {data.missing_fx.length > 0 && <p className="error">{t("查不到 {currencies} 的匯率，這些持倉暫不計入總值與權重。", { currencies: data.missing_fx.join(t("、")) })}</p>}
          <div className="cards stagger">
            {([
              [t("總成本（{currency}）", { currency: data.base_currency }), data.total_cost, (v: number) => num(v, 0), ""],
              [t("總市值（{currency}）", { currency: data.base_currency }), data.total_value, (v: number) => num(v, 0), ""],
              [t("未實現損益"), data.unrealized_pnl, (v: number) => num(v, 0), tone(data.unrealized_pnl)],
              [t("報酬率"), data.unrealized_pnl_pct, (v: number) => pct(v), tone(data.unrealized_pnl_pct)],
              [t("組合年化波動"), data.annualized_volatility, (v: number) => pct(v), ""],
              [t("組合夏普值"), data.sharpe_ratio, (v: number) => num(v), ""],
            ] as Array<[string, number | null, (v: number) => string, string]>).map(([label, v, fmt, cls]) => (
              <div className="card" key={label}>
                <div className="card-label">{label}</div>
                <div className={`card-value ${cls}`}><AnimatedNumber value={v} format={fmt} /></div>
              </div>
            ))}
          </div>
        </>
      )}

      <Tabs tabs={VIEWS} value={view} onChange={setView} />
      <div className="tab-panel" key={view}>
        {view === "holdings" && (
          <>
            <form className="toolbar" onSubmit={onAdd}>
              <input placeholder={t("代號")} value={form.symbol} required onChange={(e) => setForm({ ...form, symbol: e.target.value })} />
              <input type="number" step="any" min="0" placeholder={t("數量")} required value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} />
              <input type="number" step="any" min="0" placeholder={t("平均成本")} required value={form.avg_cost} onChange={(e) => setForm({ ...form, avg_cost: e.target.value })} />
              <input placeholder={t("備註（選填）")} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
              <button disabled={busy}>{busy ? t("處理中…") : t("新增持倉")}</button>
            </form>
            {data && (
              <div className="grid2 wide-left">
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr><th>{t("代號")}</th><th className="r">{t("數量")}</th><th className="r">{t("成本")}</th><th className="r">{t("現價")}</th><th className="r">{t("市值")}</th><th className="r">{t("損益")}</th><th className="r">{t("{currency} 市值", { currency: data.base_currency })}</th><th className="r">{t("權重")}</th><th></th></tr>
                    </thead>
                    <tbody>
                      {data.holdings.length === 0 && <tr><td colSpan={9} className="muted">{t("尚無持倉。")}</td></tr>}
                      {data.holdings.map((h) => (
                        <tr key={h.id}>
                          <td title={h.note}>{h.symbol}<br /><small className="muted">{h.currency}</small></td>
                          <td className="r">{num(h.quantity, 4)}</td>
                          <td className="r">{num(h.avg_cost)}</td>
                          <td className="r">{num(h.last_price)}</td>
                          <td className="r">{num(h.market_value)}</td>
                          <td className={`r ${tone(h.unrealized_pnl)}`}>{num(h.unrealized_pnl)}<br /><small>{pct(h.unrealized_pnl_pct)}</small></td>
                          <td className="r" title={h.fx_rate != null && h.currency !== data.base_currency ? t("匯率 {rate}", { rate: num(h.fx_rate, 4) }) : undefined}>{num(h.market_value_base, 0)}</td>
                          <td className="r">{pct(h.weight, 1)}</td>
                          <td><button className="ghost danger" disabled={busy} onClick={() => run(() => api.deleteHolding(h.id))}>{t("刪除")}</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="chart">
                  <ResponsiveContainer width="100%" height={300}>
                    <PieChart>
                      <Pie data={pie} dataKey="value" nameKey="name" innerRadius={60} outerRadius={110} label={(e) => e.name}>
                        {pie.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                      </Pie>
                      <Tooltip formatter={(v) => num(Number(v))} contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)" }} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </>
        )}
        {view === "lookthrough" && (
          lt && lt.etf_value > 0 ? (
            <>
              <h2>{t("穿透分析：實際持有的成分股")}</h2>
              <p className="muted small-text">
                {t("把持有的 ETF 拆成成分股（台股 ETF 用投信公布的完整持股，其他用 Yahoo 前十大），與直接持股合併計算。ETF 占組合 {pct}。", { pct: pct(lt.etf_value / lt.total_value, 0) })}
                {lt.overlaps.length > 0 && <> {tn("重複持有：{symbols}（同時透過多個來源持有）。", { symbols: <b>{lt.overlaps.join(t("、"))}</b> })}</>}
              </p>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>{t("標的")}</th><th>{t("名稱")}</th><th className="r">{t("實際市值（{currency}）", { currency: lt.base_currency })}</th><th className="r">{t("占組合")}</th><th>{t("來源")}</th></tr></thead>
                  <tbody className="stagger-rows">
                    {lt.exposures.slice(0, 15).map((e) => (
                      <tr key={e.symbol}>
                        <td className="mono">{e.symbol}</td>
                        <td className="muted">{e.name}</td>
                        <td className="r">{num(e.value, 0)}</td>
                        <td className="r weight-cell">{pct(e.weight, 1)}<GrowBar value={e.weight} max={lt.exposures[0]?.weight || 1} /></td>
                        <td className="small-text">{Object.entries(e.via).map(([k, v]) => `${k === DIRECT ? t(DIRECT) : k} ${pct(v / e.value, 0)}`).join(t("、"))}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <p className="muted">{t("持倉中沒有 ETF，或 ETF 的成分股資料還沒抓到。持有 ETF 後，這裡會把 ETF 拆成成分股，和直接持股合併計算實際曝險。")}</p>
          )
        )}
        {view === "dividends" && (
          dividends.length > 0 ? (
            <>
              <h2>{t("除權息行事曆")}</h2>
              <p className="muted small-text">
                {t("持倉與觀察清單中的台股（含 ETF 收益分配），過去 30 天到未來 90 天。")}
                {t("預估可領 = 現金股利 × 持有股數（未扣二代健保補充保費與匯費）。")}
                {(() => {
                  const total = dividends.filter((d) => d.est_cash && d.ex_date >= new Date().toISOString().slice(0, 10)).reduce((a, d) => a + (d.est_cash ?? 0), 0);
                  return total > 0 ? <> {tn("未來預估合計 {amount} 元。", { amount: <b>{num(total, 0)}</b> })}</> : null;
                })()}
                {t("海外商品沒有官方的除權息預告來源，未列入。")}
              </p>
              <DividendTable events={dividends} mine />
            </>
          ) : (
            <p className="muted">{t("持倉與觀察清單中的台股，過去 30 天到未來 90 天沒有除權息。海外商品沒有官方的除權息預告來源，未列入。")}</p>
          )
        )}
      </div>
    </section>
  );
}
