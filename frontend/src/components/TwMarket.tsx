import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  api,
  type ActiveMoveRow,
  type ActiveMoves,
  type ChipInvestor,
  type ChipRank,
  type Chips,
  type DividendEvent,
  money,
  num,
  pct,
  signed,
  tone,
} from "../api";
import { SkeletonBlock } from "./motion";

const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)" };
const INVESTOR: Array<[ChipInvestor, string]> = [["total", "三大法人"], ["foreign", "外資"], ["trust", "投信"], ["dealer", "自營商"]];
const STATUS_LABEL: Record<string, string> = { new: "新增", removed: "出清", increased: "加碼", decreased: "減碼" };

/** 台股代號：2330.TW、3105.TWO、或只有數字 */
export const isTwSymbol = (symbol: string) => /^\d{4,6}[A-Z]?(\.TWO?)?$/i.test(symbol.trim());

/** 個股 / ETF 頁的籌碼：三大法人買賣超與融資融券 */
export function ChipsPanel({ symbol }: { symbol: string }) {
  const [data, setData] = useState<Chips | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null);
    setError("");
    api.chips(symbol, 60).then(setData).catch((e) => setError(e.message));
  }, [symbol]);

  const chart = useMemo(
    () => (data?.series ?? []).map((p) => ({
      date: p.date.slice(5),
      外資: p.foreign_lots,
      投信: p.trust_lots,
      自營商: p.dealer_lots,
      融資餘額: p.margin_balance,
    })),
    [data],
  );

  if (error) return <p className="error">{error}</p>;
  if (!data) return <SkeletonBlock height={320} />;
  if (data.series.length === 0) {
    return <p className="muted">還沒有籌碼資料。爬蟲每天收盤後更新（法人約 16:30、融資融券約 21:00 公布），上市股票會回補最近約 3 個月。</p>;
  }
  const s = data.summary;
  const streak = (n: number) => (n === 0 ? "—" : `連${n > 0 ? "買" : "賣"} ${Math.abs(n)} 日`);
  return (
    <div className="fade-in">
      {s && (
        <div className="cards">
          {([
            [`三大法人（近 ${s.days} 日）`, signed(s.total_lots), tone(s.total_lots), "張"],
            ["外資", signed(s.foreign_lots), tone(s.foreign_lots), streak(s.foreign_streak)],
            ["投信", signed(s.trust_lots), tone(s.trust_lots), streak(s.trust_streak)],
            ["自營商", signed(s.dealer_lots), tone(s.dealer_lots), "張"],
            ["融資餘額", num(s.margin_balance, 0), "", `近 ${s.days} 日 ${s.margin_change_pct == null ? "—" : signed(s.margin_change_pct * 100, 1) + "%"}`],
            ["券資比", pct(s.short_margin_ratio, 1), "", `融券 ${num(s.short_balance, 0)} 張`],
          ] as Array<[string, string, string, string]>).map(([label, v, cls, sub]) => (
            <div className="card" key={label}>
              <div className="card-label">{label}</div>
              <div className={`card-value ${cls}`}>{v}</div>
              <div className="muted small-text">{sub}</div>
            </div>
          ))}
        </div>
      )}
      <div className="chart">
        <ResponsiveContainer width="100%" height={300}>
          <ComposedChart data={chart}>
            <CartesianGrid stroke="var(--grid)" />
            <XAxis dataKey="date" tick={{ fontSize: 11 }} minTickGap={20} />
            <YAxis yAxisId="lots" tick={{ fontSize: 11 }} tickFormatter={(v) => num(v, 0)} />
            <YAxis yAxisId="margin" orientation="right" tick={{ fontSize: 11 }} tickFormatter={(v) => num(v, 0)} />
            <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => num(Number(v), 0)} />
            <Legend />
            <Bar yAxisId="lots" dataKey="外資" stackId="inst" fill="var(--accent)" />
            <Bar yAxisId="lots" dataKey="投信" stackId="inst" fill="var(--c2)" />
            <Bar yAxisId="lots" dataKey="自營商" stackId="inst" fill="var(--c3)" />
            <Line yAxisId="margin" dataKey="融資餘額" stroke="var(--muted)" dot={false} strokeWidth={2} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <p className="muted small-text">
        單位：張（1 張 = 1,000 股）。柱狀為每日買賣超（左軸），線為融資餘額（右軸）。資料至 {s?.as_of ?? "—"}，來源：證交所、櫃買中心。
        ETF 的法人買賣多為造市與申贖避險，參考價值較低，ETF 請看申贖張數。
      </p>
    </div>
  );
}

/** 市場頁：法人買賣超排行 */
export function ChipRanking() {
  const [by, setBy] = useState<ChipInvestor>("total");
  const [days, setDays] = useState(1);
  const [buy, setBuy] = useState<ChipRank | null>(null);
  const [sell, setSell] = useState<ChipRank | null>(null);

  useEffect(() => {
    api.chipsTop(by, "buy", days).then(setBuy).catch(() => setBuy(null));
    api.chipsTop(by, "sell", days).then(setSell).catch(() => setSell(null));
  }, [by, days]);

  if (buy && buy.dates.length === 0) return null;
  const span = buy?.dates.length ? (buy.dates.length > 1 ? `${buy.dates[0]}～${buy.dates[buy.dates.length - 1]}` : buy.dates[0]) : "";
  return (
    <>
      <div className="title-row">
        <h2>法人買賣超排行{span && `（${span}）`}</h2>
        <div className="spacer" />
        <div className="segmented">
          {INVESTOR.map(([k, l]) => <button key={k} className={k === by ? "active" : ""} onClick={() => setBy(k)}>{l}</button>)}
        </div>
        <div className="segmented">
          {[1, 5].map((d) => <button key={d} className={d === days ? "active" : ""} onClick={() => setDays(d)}>{d === 1 ? "當日" : "近 5 日"}</button>)}
        </div>
      </div>
      <div className="grid2">
        <RankTable title="買超" rank={buy} />
        <RankTable title="賣超" rank={sell} />
      </div>
      <p className="muted small-text">單位：張；金額 ≈ 張數 × 最新收盤價。上市來自證交所，上櫃來自櫃買中心。</p>
    </>
  );
}

function RankTable({ title, rank }: { title: string; rank: ChipRank | null }) {
  return (
    <div className="table-wrap">
      <table className="flow-rank">
        <thead><tr><th>{title}</th><th>名稱</th><th className="r">張數</th><th className="r">金額</th></tr></thead>
        <tbody className="stagger-rows">
          {!rank && <tr><td colSpan={4} className="muted">載入中…</td></tr>}
          {rank?.rows.length === 0 && <tr><td colSpan={4} className="muted">無</td></tr>}
          {rank?.rows.map((r) => (
            <tr key={r.code}>
              <td className="mono"><Link to={`/symbol/${r.code}${r.market === "TPEx" ? ".TWO" : ".TW"}`}>{r.code}</Link></td>
              <td className="ellipsis">{r.name}</td>
              <td className={`r ${tone(r.lots)}`}>{signed(r.lots)}</td>
              <td className="r">{money(r.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** 除權息列表：mine = 投資組合（顯示持有股數與預估可領金額） */
export function DividendTable({ events, mine = false }: { events: DividendEvent[]; mine?: boolean }) {
  const today = new Date().toISOString().slice(0, 10);
  if (events.length === 0) return <p className="muted">期間內沒有除權息。</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>除權息日</th><th>代號</th><th>名稱</th><th>類型</th><th className="r">現金股利</th><th className="r">配股</th>
            {mine && <><th className="r">持有股數</th><th className="r">預估可領（元）</th></>}
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={`${e.code}-${e.ex_date}-${e.kind}`} className={e.ex_date < today ? "muted" : ""}>
              <td>{e.ex_date}{e.ex_date === today && <span className="badge">今天</span>}</td>
              <td className="mono"><Link to={`/symbol/${e.symbol}`}>{e.code}</Link></td>
              <td className="ellipsis">{e.name}</td>
              <td>除{e.kind}</td>
              <td className="r">{e.cash_dividend == null ? <span className="muted">未公告</span> : num(e.cash_dividend, 4)}</td>
              <td className="r">{e.stock_dividend == null ? "—" : num(e.stock_dividend, 4)}</td>
              {mine && (
                <>
                  <td className="r">{e.quantity == null ? <span className="muted">觀察中</span> : num(e.quantity, 0)}</td>
                  <td className="r">{e.est_cash == null ? "—" : num(e.est_cash, 0)}</td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** ETF 頁：主動式 ETF 經理人動向 */
export function ActiveEtfMoves() {
  const [data, setData] = useState<ActiveMoves | null>(null);

  useEffect(() => {
    api.etfActiveMoves(15).then(setData).catch(() => setData(null));
  }, []);

  if (!data) return null;
  if (data.etfs.length === 0) {
    return (
      <>
        <h2>主動式 ETF 經理人動向</h2>
        <p className="muted">需要至少兩期持股資料。爬蟲每天收盤後會抓取投信支援的主動式 ETF 完整持股，明天起就能比較。</p>
      </>
    );
  }
  const periods = [...new Set(data.etfs.map((e) => `${e.base_as_of} → ${e.as_of}`))];
  return (
    <>
      <h2>主動式 ETF 經理人動向</h2>
      <p className="muted small-text">
        比較 {data.etfs.length} 檔主動式 ETF 最新兩期的持股（{periods.join("、")}），已扣除申購買回造成的被動增減，只計經理人主動買賣。
        「幾檔同時加碼」比單一 ETF 的進出更有參考價值。
      </p>
      <div className="grid2">
        <MovesTable title="同時加碼" rows={data.buys} side="buy" />
        <MovesTable title="同時減碼" rows={data.sells} side="sell" />
      </div>
    </>
  );
}

function MovesTable({ title, rows, side }: { title: string; rows: ActiveMoveRow[]; side: "buy" | "sell" }) {
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>{title}</th><th className="r">檔數</th><th className="r">淨張數</th><th className="r">金額</th><th>ETF</th></tr></thead>
        <tbody className="stagger-rows">
          {rows.length === 0 && <tr><td colSpan={5} className="muted">無</td></tr>}
          {rows.map((r) => {
            const list = side === "buy" ? r.buyers : r.sellers;
            return (
              <tr key={r.code}>
                <td><Link to={`/symbol/${r.symbol}`} className="mono">{r.code}</Link> {r.name}<br /><small className="muted">{r.industry}</small></td>
                <td className="r">{list.length}{(side === "buy" ? r.sellers : r.buyers).length > 0 && <small className="muted"> / 反向 {(side === "buy" ? r.sellers : r.buyers).length}</small>}</td>
                <td className={`r ${tone(r.net_lots)}`}>{signed(r.net_lots)}</td>
                <td className="r">{money(r.net_amount)}</td>
                <td className="small-text tag-cell">
                  {list.map((e) => (
                    <span key={e.etf} title={e.etf_name} className="tag">{e.etf} {STATUS_LABEL[e.status] ?? ""} {signed(e.lots)}</span>
                  ))}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
