import { useEffect, useMemo, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, type EtfCompare, type EtfHolder, type Period, money, num, pct, signed, tone } from "../api";
import { GrowBar, Segmented, SkeletonBlock, Tabs, useTabParam } from "../components/motion";
import PeriodPicker from "../components/PeriodPicker";
import TwEtfDetail from "../components/TwEtfDetail";
import { ActiveEtfMoves } from "../components/TwMarket";
import { t, tk, tn } from "../i18n";
import { etfCategoryLabel } from "../labels";

const COLORS = ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)", "var(--c5)"];
const QUICK = ["0050.TW", "006208.TW", "00878.TW", "0056.TW", "00679B.TWO", "SPY", "VOO", "QQQ", "VTI", "SCHD"];
const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)" };

type View = "compare" | "holdings" | "official" | "moves";
const VIEWS: Array<[View, string]> = [
  ["compare", tk("費用與績效")],
  ["holdings", tk("持股比較")],
  ["official", tk("申贖與張數")],
  ["moves", tk("持股動向")],
];
const VIEW_KEYS = VIEWS.map(([k]) => k);
type HoldingsView = "overlap" | "table" | "sectors";
const HOLDINGS_VIEWS: Array<[HoldingsView, string]> = [["overlap", tk("重疊度")], ["table", tk("成分股對照")], ["sectors", tk("產業配置")]];
const HOLDINGS_KEYS = HOLDINGS_VIEWS.map(([k]) => k);
type MovesView = "active" | "holders";
const MOVES_VIEWS: Array<[MovesView, string]> = [["active", tk("主動式 ETF 動向")], ["holders", tk("查詢持有的 ETF")]];
const MOVES_KEYS = MOVES_VIEWS.map(([k]) => k);

function overlapColor(v: number) {
  const a = Math.min(1, v / 0.6) * 0.75;
  return `color-mix(in srgb, var(--accent) ${Math.round(a * 100)}%, transparent)`;
}

export default function Etf() {
  const [pool, setPool] = useState<string[]>(QUICK);
  const [selected, setSelected] = useState<string[]>(["0050.TW", "006208.TW", "00878.TW"]);
  const [extra, setExtra] = useState("");
  const [period, setPeriod] = useState<Period>("1y");
  const [data, setData] = useState<EtfCompare | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [holderQ, setHolderQ] = useState("");
  const [holders, setHolders] = useState<EtfHolder[] | null>(null);
  const [onlyCommon, setOnlyCommon] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [view, setView] = useTabParam(VIEW_KEYS, "compare");
  const [holdingsView, setHoldingsView] = useTabParam(HOLDINGS_KEYS, "overlap", "view");
  const [movesView, setMovesView] = useTabParam(MOVES_KEYS, "active", "view");

  // 先載入觀察清單中的 ETF 作為預設選擇，再做第一次比較（否則畫面上選取的與比較結果不一致）
  const [ready, setReady] = useState(false);
  useEffect(() => {
    api.listAssets().then((a) => {
      const etfs = a.filter((x) => x.asset_type === "etf").map((x) => x.symbol);
      if (etfs.length) {
        setPool((p) => [...new Set([...etfs, ...p])]);
        if (etfs.length >= 2) setSelected(etfs.slice(0, 3));
      }
    }).catch(() => {}).finally(() => setReady(true));
  }, []);

  const run = async () => {
    if (selected.length < 2) {
      setError(t("請至少選擇 2 檔 ETF"));
      return;
    }
    setBusy(true);
    setError("");
    try {
      const res = await api.etfCompare(selected, period);
      setData(res);
      setFocus(res.symbols[0]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (ready) run();
    // 只在第一次與期間變更時自動比較
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [period, ready]);

  const toggle = (s: string) =>
    setSelected((cur) => (cur.includes(s) ? cur.filter((x) => x !== s) : cur.length < 5 ? [...cur, s] : cur));
  const addExtra = () => {
    const s = extra.trim().toUpperCase();
    if (!s) return;
    setPool((p) => (p.includes(s) ? p : [s, ...p]));
    setSelected((cur) => (cur.includes(s) || cur.length >= 5 ? cur : [...cur, s]));
    setExtra("");
  };
  const lookup = async () => {
    if (!holderQ.trim()) return;
    setHolders(await api.etfHolders(holderQ.trim()).catch(() => []));
  };

  const insights = useMemo(() => {
    if (!data) return [];
    const out: string[] = [];
    const syms = data.symbols;
    let best: [string, string, number] | null = null;
    for (let i = 0; i < syms.length; i++)
      for (let j = i + 1; j < syms.length; j++) {
        const v = data.overlap[syms[i]][syms[j]];
        if (!best || v > best[2]) best = [syms[i], syms[j], v];
      }
    if (best) {
      const [a, b, v] = best;
      const full = [a, b].every((s) => data.profiles.find((p) => p.symbol === s)?.holdings_source === "issuer");
      const basis = full ? t("完整持股（共同持有 {n} 檔）", { n: data.common?.[a]?.[b] ?? 0 }) : t("前十大持股");
      out.push(v >= 0.3
        ? t("{a} 與 {b} {basis}重疊 {pct}，同時持有的分散效果有限，可擇一保留。", { a, b, basis, pct: pct(v, 0) })
        : t("重疊最高的是 {a} 與 {b}（{basis}，{pct}），整體重疊不高，組合起來有分散效果。", { a, b, basis, pct: pct(v, 0) }));
    }
    const withFee = data.profiles.filter((p) => p.expense_ratio != null);
    if (withFee.length >= 2) {
      const cheap = withFee.reduce((m, p) => ((p.expense_ratio ?? 1) < (m.expense_ratio ?? 1) ? p : m));
      const dear = withFee.reduce((m, p) => ((p.expense_ratio ?? 0) > (m.expense_ratio ?? 0) ? p : m));
      out.push(t("內扣費用最低：{cheap}（{cheapPct}）；最高：{dear}（{dearPct}）。長期持有時費用差距會複利放大。", { cheap: cheap.symbol, cheapPct: pct(cheap.expense_ratio, 2), dear: dear.symbol, dearPct: pct(dear.expense_ratio, 2) }));
    }
    // 台股 ETF 官方資料：折溢價與配息
    for (const p of data.profiles) {
      const prem = p.tw?.premium_pct;
      if (prem != null && Math.abs(prem) >= 1)
        out.push(prem > 0
          ? t("{symbol} 目前溢價 {pct}%，市價高於淨值；此時買進的成本較高，可等折溢價收斂再交易。", { symbol: p.symbol, pct: prem.toFixed(2) })
          : t("{symbol} 目前折價 {pct}%，市價低於淨值；可等折溢價收斂再交易。", { symbol: p.symbol, pct: Math.abs(prem).toFixed(2) }));
    }
    for (const p of data.profiles) {
      const ch = p.tw?.units_change;
      if (ch && p.tw?.units)
      {
        const v = { symbol: p.symbol, lots: num(Math.abs(ch) / 1000, 0), pct: pct(Math.abs(ch) / (p.tw.units - ch), 2) };
        out.push(ch > 0 ? t("{symbol} 最近一個交易日淨申購 {lots} 張（占已發行 {pct}）。", v) : t("{symbol} 最近一個交易日淨買回 {lots} 張（占已發行 {pct}）。", v));
      }
    }
    const withYield = data.profiles.filter((p) => p.tw?.dividend_yield != null && (p.tw?.dividend_12m ?? 0) > 0);
    if (withYield.length >= 2) {
      const top = withYield.reduce((m, p) => ((p.tw!.dividend_yield ?? 0) > (m.tw!.dividend_yield ?? 0) ? p : m));
      out.push(t("近 12 個月殖利率最高：{symbol}（{pct}）。配息會從淨值扣除，請同時比較含息總報酬。", { symbol: top.symbol, pct: pct(top.tw!.dividend_yield, 2) }));
    }
    const issuer = data.profiles.filter((p) => p.holdings_source === "issuer").map((p) => p.symbol);
    if (issuer.length)
      out.push(t("{symbols} 使用投信公布的完整持股張數（不只前十大），重疊度與穿透分析較準確。", { symbols: issuer.join(t("、")) }));
    const noHoldings = data.profiles.filter((p) => p.holdings.length === 0).map((p) => p.symbol);
    if (noHoldings.length)
      out.push(t("{symbols} 沒有成分股資料（Yahoo 未提供，常見於債券 ETF），重疊度以 0 計，僅供參考。", { symbols: noHoldings.join(t("、")) }));
    const conc = data.profiles.reduce((m, p) => ((p.top1_weight ?? 0) > (m.top1_weight ?? 0) ? p : m));
    if ((conc.top1_weight ?? 0) > 0.25)
      out.push(t("{symbol} 最大持股占 {pct}，個股集中度高，表現會高度受單一公司影響。", { symbol: conc.symbol, pct: pct(conc.top1_weight, 0) }));
    const m = data.metrics;
    const bestSharpe = Object.entries(m).sort((x, y) => y[1].sharpe_ratio - x[1].sharpe_ratio)[0];
    if (bestSharpe) out.push(t("此期間風險調整後報酬最佳：{symbol}（夏普值 {v}）。", { symbol: bestSharpe[0], v: bestSharpe[1].sharpe_ratio.toFixed(2) }));
    return out;
  }, [data]);

  const focused = data?.profiles.find((p) => p.symbol === focus);

  return (
    <section>
      <div className="title-row">
        <h1>{t("ETF 比較工具")}</h1>
        <span className="muted">{t("自動抓取成分股、產業配置與費用率；台股 ETF 另有證交所的淨值、折溢價、受益人數與配息")}</span>
      </div>

      <Tabs tabs={VIEWS} value={view} onChange={setView} />
      <div className="tab-panel" key={view === "moves" ? "moves" : "compare"}>
        {view !== "moves" && (
          <>
            <div className="panel controls">
              <div>
                <div className="label">{t("選擇 2～5 檔 ETF")}</div>
                <div className="chips">
                  {pool.map((s) => (
                    <button key={s} className={`chip ${selected.includes(s) ? "active" : ""}`} onClick={() => toggle(s)}>{s}</button>
                  ))}
                  <input className="small" placeholder={t("其他代號，如 00919、00679B、VT")} value={extra}
                    onChange={(e) => setExtra(e.target.value)} onKeyDown={(e) => e.key === "Enter" && addExtra()} aria-label={t("加入 ETF 代號")} />
                </div>
              </div>
              <div className="controls-row">
                <div>
                  <div className="label">{t("績效期間")}</div>
                  <PeriodPicker value={period} onChange={setPeriod} />
                </div>
                <div className="spacer" />
                <button onClick={run} disabled={busy}>{busy ? t("抓取中…") : t("開始比較")}</button>
              </div>
            </div>
            {error && <p className="error">{error}</p>}
            {busy && !data && <SkeletonBlock height={360} />}

            {data && (
              <div className={busy ? "dim" : "fade-in"} key={data.symbols.join() + view}>
                {view === "compare" && (
                  <>
                    <div className="etf-cards stagger">
                      {data.profiles.map((p, i) => (
                        <div key={p.symbol} className="etf-card" style={{ borderTopColor: COLORS[i] }}>
                          <div className="factor-head">
                            <b>{p.symbol}</b>
                            {p.data_source === "demo" && <span className="badge">{t("模擬")}</span>}
                          </div>
                          <small className="muted ellipsis">{p.name}</small>
                          <dl>
                            {p.tw?.index_name && <><dt>{t("追蹤指數")}</dt><dd className="ellipsis" title={p.tw.index_name}>{p.tw.index_name}</dd></>}
                            <dt>{t("內扣費用")}</dt><dd>{pct(p.expense_ratio, 2)}</dd>
                            <dt>{t("規模")}</dt><dd>{money(p.total_assets)}</dd>
                            {p.tw && <>
                              <dt>{t("淨值")}</dt><dd>{num(p.tw.nav, 2)}</dd>
                              <dt>{t("折溢價")}</dt><dd className={tone(p.tw.premium_pct)}>{p.tw.premium_pct == null ? "—" : `${p.tw.premium_pct > 0 ? "+" : ""}${p.tw.premium_pct.toFixed(2)}%`}</dd>
                              {p.tw.units != null && <><dt>{t("已發行")}</dt><dd>{t("{n} 張", { n: num(p.tw.units / 1000, 0) })}</dd></>}
                              {p.tw.units_change != null && <><dt>{t("當日申贖")}</dt><dd className={tone(p.tw.units_change)}>{t("{n} 張", { n: signed(p.tw.units_change / 1000) })}</dd></>}
                              {p.tw.holders != null && <><dt>{t("受益人數")}</dt><dd>{num(p.tw.holders, 0)}</dd></>}
                              {p.tw.dividends.length > 0 && <><dt>{t("近 12 月配息")}</dt><dd>{t("{amount}（{pct}）", { amount: num(p.tw.dividend_12m, 2), pct: pct(p.tw.dividend_yield, 2) })}</dd></>}
                            </>}
                            <dt>{t("周轉率")}</dt><dd>{pct(p.turnover, 0)}</dd>
                            <dt>{t("前十大占比")}</dt><dd>{pct(p.top10_weight, 1)}</dd>
                            <dt>{t("最大持股")}</dt><dd>{pct(p.top1_weight, 1)}</dd>
                          </dl>
                          <small className="muted ellipsis">
                            {p.family || "—"}
                            {p.tw && ` · ${p.tw.market === "TPEx" ? t("上櫃") : t("上市")}${p.tw.category ? ` · ${etfCategoryLabel(p.tw.category)}` : ""}`}
                          </small>
                        </div>
                      ))}
                    </div>

                    {insights.length > 0 && <ul className="signals stagger">{insights.map((t) => <li key={t}>{t}</li>)}</ul>}

                    {data.normalized.length === 0 && <p className="muted">{t("這段期間沒有共同的交易日，無法比較績效。")}</p>}
                    {data.normalized.length > 0 && (
                      <div className="grid2 side-table">
                        <div>
                          <h2>{t("累積績效（起點 = 100）")}</h2>
                          <div className="chart">
                            <ResponsiveContainer width="100%" height={300}>
                              <LineChart data={data.normalized}>
                                <CartesianGrid stroke="var(--grid)" />
                                <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 12 }} />
                                <YAxis domain={["auto", "auto"]} width={45} tick={{ fontSize: 12 }} />
                                <Tooltip contentStyle={TOOLTIP_STYLE} />
                                <Legend />
                                {data.symbols.map((s, i) => <Line key={s} dataKey={s} stroke={COLORS[i]} dot={false} strokeWidth={2} />)}
                              </LineChart>
                            </ResponsiveContainer>
                          </div>
                        </div>
                        <div>
                          <h2>{t("風險報酬")}</h2>
                          <div className="table-wrap">
                            <table>
                              <thead><tr><th>ETF</th><th className="r">{t("報酬")}</th><th className="r">{t("波動")}</th><th className="r">{t("夏普值")}</th><th className="r">{t("回撤")}</th></tr></thead>
                              <tbody>
                                {data.symbols.filter((s) => data.metrics[s]).map((s) => {
                                  const m = data.metrics[s];
                                  return (
                                    <tr key={s}>
                                      <td>{s}</td>
                                      <td className={`r ${tone(m.period_return)}`}>{pct(m.period_return, 1)}</td>
                                      <td className="r">{pct(m.annualized_volatility, 1)}</td>
                                      <td className="r">{num(m.sharpe_ratio)}</td>
                                      <td className="r down">{pct(m.max_drawdown, 1)}</td>
                                    </tr>
                                  );
                                })}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      </div>
                    )}
                  </>
                )}
                {view === "holdings" && (
                  <>
                    <div className="sub-nav-row">
                      <Segmented label={tk("持股比較的內容")} options={HOLDINGS_VIEWS} value={holdingsView} onChange={setHoldingsView} />
                    </div>
                    {holdingsView === "overlap" && (
                    <div className="grid2">
                      <div>
                        <h2>{t("持股重疊度")}</h2>
                        <div className="table-wrap">
                          <table className="corr">
                            <thead><tr><th></th>{data.symbols.map((s) => <th key={s}>{s}</th>)}</tr></thead>
                            <tbody>
                              {data.symbols.map((r) => (
                                <tr key={r}>
                                  <th>{r}</th>
                                  {data.symbols.map((c) => {
                                    const v = data.overlap[r][c];
                                    const n = data.common?.[r]?.[c];
                                    return (
                                      <td key={c} style={{ background: r === c ? "var(--panel-2)" : overlapColor(v) }}>
                                        {r === c ? "—" : pct(v, 0)}
                                        {r !== c && n != null && <small className="muted overlap-count">{t("{n} 檔", { n })}</small>}
                                      </td>
                                    );
                                  })}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                        <p className="muted small-text">
                          {t("重疊度 = 兩檔共同持股的權重取較小者加總；下方數字為共同持有的成分股檔數。")}
                          {data.profiles.every((p) => p.holdings_source === "issuer")
                            ? t("台股 ETF 以投信公布的完整持股張數換算。")
                            : t("Yahoo 只提供前十大持股，這些 ETF 的實際重疊可能更高。")}
                        </p>
                      </div>
                      <div>
                        <h2>{t("{symbol} 前十大持股", { symbol: focused?.symbol ?? "" })}{focused?.holdings_source === "issuer" && <small className="muted">{t("（完整持股共 {n} 檔，投信公布 {date}）", { n: focused.holdings.length, date: focused.holdings_as_of ?? "" })}</small>}</h2>
                        {data.profiles.length > 1 && (
                          <div className="sub-nav-row">
                            <Segmented label={tk("選擇 ETF")} options={data.symbols.map((x) => [x, x] as [string, string])} value={focused?.symbol ?? ""} onChange={setFocus} />
                          </div>
                        )}
                        <div className="panel holdings-list">
                          {focused?.holdings.slice(0, 10).map((h) => (
                            <div key={h.symbol} className="holding-row">
                              <span className="mono">{h.symbol}</span>
                              <span className="muted ellipsis">{h.name}</span>
                              <span className="r">{h.lots != null ? `${t("{n} 張", { n: num(h.lots, 0) })} · ` : ""}{pct(h.weight, 2)}</span>
                              <GrowBar value={h.weight} max={Math.max(...(focused?.holdings.map((x) => x.weight) ?? [1]))} />
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                    )}
                    {holdingsView === "table" && <>
                    <div className="title-row" style={{ marginTop: "1.5rem" }}>
                      <h2 style={{ margin: 0 }}>{t("成分股對照")}</h2>
                      <div className="spacer" />
                      <label className="muted small-text">
                        <input type="checkbox" checked={onlyCommon} onChange={(e) => setOnlyCommon(e.target.checked)} /> {t("只看共同持有")}
                      </label>
                    </div>
                    <p className="muted small-text">
                      {(() => {
                        const full = data.profiles.filter((p) => p.holdings_source === "issuer").map((p) => p.symbol);
                        const top = data.profiles.filter((p) => p.holdings_source !== "issuer").map((p) => p.symbol);
                        return [
                          full.length ? t("{symbols}：投信公布的完整持股（權重與張數）", { symbols: full.join(t("、")) }) : "",
                          top.length ? t("{symbols}：只有 Yahoo 前十大比例", { symbols: top.join(t("、")) }) : "",
                        ].filter(Boolean).join(t("；"));
                      })()}
                      {t("。共 {n} 檔成分股，{common} 檔被兩檔以上持有。", { n: data.holdings.length, common: data.holdings.filter((h) => h.count > 1).length })}
                    </p>
                    {(() => {
                      const rows = data.holdings.filter((h) => !onlyCommon || h.count > 1);
                      const shown = showAll ? rows : rows.slice(0, 30);
                      return (
                        <>
                          <div className="table-wrap">
                            <table>
                              <thead>
                                <tr><th>{t("股票")}</th><th>{t("名稱")}</th>{data.symbols.map((s, i) => <th key={s} className="r" style={{ color: COLORS[i] }}>{s}</th>)}<th className="r">{t("共同持有")}</th></tr>
                              </thead>
                              <tbody className="stagger-rows">
                                {shown.map((h) => (
                                  <tr key={h.symbol}>
                                    <td className="mono">{h.symbol}</td>
                                    <td className="muted">{h.name}</td>
                                    {data.symbols.map((s, i) => (
                                      <td key={s} className="r weight-cell">
                                        {h.weights[s] != null ? pct(h.weights[s], 2) : <span className="muted">—</span>}
                                        {h.lots?.[s] != null && <small className="muted lots-cell">{t("{n} 張", { n: num(h.lots[s], 0) })}</small>}
                                        {h.weights[s] != null && <GrowBar value={h.weights[s]} max={0.3} color={COLORS[i]} />}
                                      </td>
                                    ))}
                                    <td className="r">{h.count > 1 ? <span className="badge">{t("{n} 檔", { n: h.count })}</span> : ""}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                          {rows.length > 30 && (
                            <button className="ghost" onClick={() => setShowAll((v) => !v)}>
                              {showAll ? t("收合") : t("顯示全部 {n} 檔", { n: rows.length })}
                            </button>
                          )}
                        </>
                      );
                    })()}

                    </>}
                    {holdingsView === "sectors" && (data.sectors.length === 0 ? <p className="muted">{t("所選的 ETF 沒有產業配置資料。")}</p> : (
                      <>
                        <h2>{t("產業配置")}</h2>
                        <div className="chart">
                          <ResponsiveContainer width="100%" height={Math.max(280, data.sectors.length * 34)}>
                            <BarChart data={data.sectors.map((r) => ({ ...r, ...Object.fromEntries(data.symbols.map((s) => [s, Number(r[s]) * 100])) }))}
                              layout="vertical" margin={{ left: 10, right: 20 }}>
                              <CartesianGrid stroke="var(--grid)" horizontal={false} />
                              <XAxis type="number" unit="%" tick={{ fontSize: 12 }} />
                              <YAxis type="category" dataKey="label" width={90} tick={{ fontSize: 12 }} />
                              <Tooltip formatter={(v) => `${Number(v).toFixed(1)}%`} contentStyle={TOOLTIP_STYLE} />
                              <Legend />
                              {data.symbols.map((s, i) => <Bar key={s} dataKey={s} fill={COLORS[i]} radius={[0, 3, 3, 0]} />)}
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      </>
                    ))}
                  </>
                )}
                {view === "official" && <OfficialData profiles={data.profiles} focus={focus} onFocus={setFocus} />}
              </div>
            )}
          </>
        )}
        {view === "moves" && (
          <div className="sub-nav-row">
            <Segmented label={tk("持股動向的內容")} options={MOVES_VIEWS} value={movesView} onChange={setMovesView} />
          </div>
        )}
        {view === "moves" && movesView === "active" && <ActiveEtfMoves />}
        {view === "moves" && movesView === "holders" && (
          <>
            <h2>{t("哪些 ETF 持有這檔股票？")}</h2>
            <div className="toolbar">
              <input placeholder={t("股票代號，如 2330.TW、NVDA")} value={holderQ} onChange={(e) => setHolderQ(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && lookup()} aria-label={t("股票代號")} />
              <button onClick={lookup}>{t("查詢")}</button>
            </div>
            {holders && (
              holders.length === 0 ? <p className="muted">{t("在已抓取的 ETF 中找不到。台股 ETF 以投信公布的完整持股比對；其他 ETF 只比對前十大持股。")}</p> : (
                <>
                  {holders.some((h) => h.lots != null) && (
                    <p className="muted small-text">
                      {tn("台股 ETF 合計持有 {n} 張", { n: <b>{num(holders.reduce((s, h) => s + (h.lots ?? 0), 0), 0)}</b> })}
                      {holders.some((h) => h.active_lots != null) &&
                        t("（最近一期主動增減 {n} 張）", { n: signed(holders.reduce((s, h) => s + (h.active_lots ?? 0), 0)) })}
                    </p>
                  )}
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>ETF</th><th>{t("名稱")}</th><th className="r">{t("持有張數")}</th><th className="r">{t("主動增減（張）")}</th><th className="r">{t("權重")}</th><th>{t("資料")}</th></tr></thead>
                      <tbody className="stagger-rows">
                        {holders.map((h) => (
                          <tr key={h.etf}>
                            <td>{h.etf}</td>
                            <td className="muted">{h.name}</td>
                            <td className="r">{h.lots != null ? num(h.lots, 0) : h.shares != null ? t("{n} 股", { n: num(h.shares, 0) }) : "—"}</td>
                            <td className={`r ${tone(h.active_lots)}`}>{signed(h.active_lots)}</td>
                            <td className="r">{pct(h.weight, 2)}</td>
                            <td className="muted small-text">{h.source === "issuer" ? t("投信 {date}", { date: h.as_of ?? "" }) : t("Yahoo 前十大")}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )
            )}
          </>
        )}
      </div>
    </section>
  );
}

/** 台股 ETF 的官方資料：申贖、完整持股張數與變化（只有台股 ETF 有） */
function OfficialData({ profiles, focus, onFocus }: { profiles: EtfCompare["profiles"]; focus: string | null; onFocus: (s: string) => void }) {
  const tw = profiles.filter((p) => p.tw);
  if (tw.length === 0) {
    return <p className="muted">{t("所選的 ETF 都不是台股 ETF，沒有證交所與投信公布的申贖、持股張數資料。")}</p>;
  }
  const current = tw.find((p) => p.symbol === focus)?.symbol ?? tw[0].symbol;
  return (
    <>
      {tw.length > 1 && (
        <div className="title-row" style={{ marginTop: "1rem" }}>
          <Segmented label={tk("選擇 ETF")} options={tw.map((p) => [p.symbol, p.symbol] as [string, string])} value={current} onChange={onFocus} />
        </div>
      )}
      <TwEtfDetail key={current} symbol={current} />
    </>
  );
}
