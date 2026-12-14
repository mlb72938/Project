import { useEffect, useMemo, useRef, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, LabelList, Legend, Line, LineChart, ResponsiveContainer,
  Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis,
} from "recharts";
import { api, type OptimizeResult, type StrategyPortfolio, num, pct } from "../api";
import CorrelationTable, { correlationNote, correlationTitle } from "../components/CorrelationTable";
import { AnimatedNumber, GrowBar, SkeletonBlock, Tabs, useTabParam } from "../components/motion";
import { t, tk, tn, translated } from "../i18n";

const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)", padding: ".5rem .75rem", borderRadius: 6 };
const STRAT_COLOR: Record<string, string> = {
  current: "var(--text)",
  min_variance: "var(--c4)",
  max_sharpe: "var(--up)",
  risk_parity: "var(--c3)",
  equal_weight: "var(--c2)",
  aggressive: "var(--c8)",
};
const STRAT_DESC: Record<string, string> = translated({
  current: tk("依你目前持倉市值計算的權重"),
  min_variance: tk("保守：效率前緣上波動最低的組合"),
  max_sharpe: tk("穩健：每單位風險報酬最高（切線組合）"),
  risk_parity: tk("每項資產貢獻相同的風險，不依賴預期報酬"),
  equal_weight: tk("每項資產權重相同，最簡單的分散方式"),
  aggressive: tk("積極：效率前緣上偏高報酬、高波動的位置"),
});
const PERIODS = [["1y", tk("1 年")], ["2y", tk("2 年")], ["3y", tk("3 年")], ["5y", tk("5 年")]] as const;

type View = "strategies" | "weights" | "correlation" | "backtest";
const VIEWS: Array<[View, string]> = [
  ["strategies", tk("策略比較")],
  ["weights", tk("權重與建議")],
  ["correlation", tk("相關係數")],
  ["backtest", tk("歷史回測")],
];
const VIEW_KEYS = VIEWS.map(([k]) => k);

// 散佈圖的點（百分比）
type Pt = { x: number; y: number; name?: string; sharpe?: number | null };
const toPt = (p: { vol: number; ret: number; sharpe?: number | null }, name?: string): Pt => ({
  x: p.vol * 100, y: p.ret * 100, name, sharpe: p.sharpe,
});

function ScatterTip({ active, payload }: { active?: boolean; payload?: Array<{ payload: Pt }> }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div style={TOOLTIP_STYLE}>
      {p.name && <b>{p.name}</b>}
      <div>{t("預期年化報酬 {pct}%", { pct: p.y.toFixed(2) })}</div>
      <div>{t("年化波動 {pct}%", { pct: p.x.toFixed(2) })}</div>
      {p.sharpe != null && <div>{t("夏普值 {v}", { v: p.sharpe.toFixed(2) })}</div>}
    </div>
  );
}

export default function Allocation() {
  const [universe, setUniverse] = useState<string[]>([]);
  const [held, setHeld] = useState<string[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [extra, setExtra] = useState("");
  const [period, setPeriod] = useState<string>("3y");
  const [maxW, setMaxW] = useState(0.6);
  const [data, setData] = useState<OptimizeResult | null>(null);
  const [focus, setFocus] = useState("max_sharpe");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [view, setView] = useTabParam(VIEW_KEYS, "strategies");

  useEffect(() => {
    Promise.all([api.portfolio(), api.listAssets()]).then(([pf, wl]) => {
      const h = [...new Set(pf.holdings.map((x) => x.symbol))];
      setHeld(h);
      setUniverse([...new Set([...h, ...wl.map((a) => a.symbol)])]);
      setSelected(h.length >= 2 ? h : wl.slice(0, 4).map((a) => a.symbol));
    });
  }, []);

  const run = async (symbols = selected) => {
    if (symbols.length < 2) {
      setError(t("請至少選擇 2 檔商品"));
      return;
    }
    setBusy(true);
    setError("");
    try {
      const res = await api.optimize(symbols, period, maxW);
      setData(res);
      setFocus("max_sharpe");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  // 第一次取得清單後自動計算一次
  const autoRan = useRef(false);
  useEffect(() => {
    if (!autoRan.current && selected.length >= 2) {
      autoRan.current = true;
      run(selected);
    }
  }, [selected]);

  const toggle = (s: string) => setSelected((cur) => (cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s]));
  const addExtra = () => {
    const s = extra.trim().toUpperCase();
    if (!s) return;
    setUniverse((u) => (u.includes(s) ? u : [...u, s]));
    setSelected((cur) => (cur.includes(s) ? cur : [...cur, s]));
    setExtra("");
  };

  const ports = useMemo(() => Object.fromEntries((data?.portfolios ?? []).map((p) => [p.key, p])), [data]);
  const focused: StrategyPortfolio | undefined = ports[focus];
  const current = ports.current;

  const cloud = useMemo(() => (data?.cloud ?? []).map((p) => toPt(p)), [data]);
  const frontier = useMemo(() => (data?.frontier ?? []).map((p) => toPt(p, t("效率前緣"))), [data]);
  const assets = useMemo(() => (data?.assets ?? []).map((a) => toPt(a, a.symbol)), [data]);

  const weightRows = data?.symbols.map((s) => ({
    symbol: s,
    weight: (focused?.weights[s] ?? 0) * 100,
    risk: (focused?.risk_contrib[s] ?? 0) * 100,
  }));

  return (
    <section>
      <div className="title-row">
        <h1>{t("資產配置 · 效率前緣")}</h1>
        <span className="muted">{t("以現代投資組合理論（MPT）比較不同配置的風險與報酬")}</span>
      </div>

      <div className="panel controls">
        <div>
          <div className="label">{t("商品（預設為目前持倉）")}</div>
          <div className="chips">
            {universe.map((s) => (
              <button key={s} className={`chip ${selected.includes(s) ? "active" : ""}`} onClick={() => toggle(s)}>
                {s}{held.includes(s) && " ●"}
              </button>
            ))}
            <input className="small" placeholder={t("加入代號，如 TLT、GLD")} value={extra}
              onChange={(e) => setExtra(e.target.value)} onKeyDown={(e) => e.key === "Enter" && addExtra()} />
          </div>
        </div>
        <div className="controls-row">
          <div>
            <div className="label">{t("估計期間")}</div>
            <div className="segmented">
              {PERIODS.map(([k, l]) => (
                <button key={k} className={k === period ? "active" : ""} onClick={() => setPeriod(k)}>{t(l)}</button>
              ))}
            </div>
          </div>
          <div className="slider">
            <div className="label">{tn("單一資產上限：{pct}", { pct: <b>{(maxW * 100).toFixed(0)}%</b> })}</div>
            <input type="range" min={0.1} max={1} step={0.05} value={maxW} onChange={(e) => setMaxW(Number(e.target.value))} />
          </div>
          <div className="spacer" />
          <button onClick={() => run()} disabled={busy}>{busy ? t("計算中…") : t("計算最佳配置")}</button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {busy && !data && <SkeletonBlock height={420} />}

      {data && (
        <div className={busy ? "dim" : "fade-in"}>
          <p className="muted small-text">
            {t("樣本：{start} ～ {end}（{n} 個共同交易日），無風險利率 {rf}，單一資產上限 {max}。只做多、不含交易成本。", { start: data.start, end: data.end, n: data.observations, rf: pct(data.risk_free, 1), max: pct(data.max_weight, 0) })}
          </p>

          <Tabs tabs={VIEWS} value={view} onChange={setView} />
          <div className="tab-panel" key={view}>
            {view === "strategies" && (
              <>
                <h2>{t("效率前緣")}</h2>
                <div className="chart">
                  <ResponsiveContainer width="100%" height={440}>
                    <ScatterChart margin={{ top: 20, right: 30, bottom: 20, left: 10 }}>
                      <CartesianGrid stroke="var(--grid)" />
                      <XAxis type="number" dataKey="x" name={t("年化波動")} unit="%" tick={{ fontSize: 12 }} domain={["auto", "auto"]}
                        label={{ value: t("年化波動（風險）%"), position: "insideBottom", offset: -10, fontSize: 12 }} />
                      <YAxis type="number" dataKey="y" name={t("年化報酬")} unit="%" tick={{ fontSize: 12 }} domain={["auto", "auto"]} width={60}
                        label={{ value: t("預期年化報酬 %"), angle: -90, position: "insideLeft", fontSize: 12 }} />
                      <ZAxis range={[18, 18]} />
                      <Tooltip content={<ScatterTip />} />
                      <Legend verticalAlign="top" height={30} />
                      <Scatter name={t("隨機組合")} data={cloud} fill="var(--muted)" fillOpacity={0.22} isAnimationActive={false} />
                      <Scatter name={t("效率前緣")} data={frontier} fill="var(--accent)" line={{ stroke: "var(--accent)", strokeWidth: 3 }}
                        shape={() => <g />} animationDuration={900} />
                      <Scatter name={t("單一資產")} data={assets} fill="var(--c6)"
                        shape={(p: { cx?: number; cy?: number }) => <rect x={(p.cx ?? 0) - 5} y={(p.cy ?? 0) - 5} width={10} height={10} fill="var(--c6)" />}>
                        <LabelList dataKey="name" position="right" fontSize={11} fill="var(--muted)" />
                      </Scatter>
                      {data.portfolios.map((p) => (
                        <Scatter key={p.key} name={p.name} data={[toPt(p, p.name)]} fill={STRAT_COLOR[p.key]}
                          shape={(s: { cx?: number; cy?: number }) => (
                            <circle cx={s.cx} cy={s.cy} r={p.key === focus ? 10 : 7} fill={STRAT_COLOR[p.key]}
                              stroke="var(--panel)" strokeWidth={2} className="strategy-dot" onClick={() => setFocus(p.key)} />
                          )} />
                      ))}
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
                <p className="muted small-text">
                  {t("灰點為 1,500 組隨機權重組合；藍線為效率前緣（相同風險下報酬最高的組合）。位於前緣下方代表承擔了相同風險卻得到較少報酬。點擊彩色圓點可查看該配置。")}
                </p>

                <h2>{t("配置策略比較")}</h2>
                <div className="strategy-grid stagger">
                  {data.portfolios.map((p) => (
                    <button key={p.key} className={`strategy-card ${p.key === focus ? "active" : ""}`}
                      style={{ borderTopColor: STRAT_COLOR[p.key] }} onClick={() => setFocus(p.key)}>
                      <b>{p.name}</b>
                      <small className="muted">{STRAT_DESC[p.key]}</small>
                      <div className="strategy-stats">
                        <span>{t("報酬")}<b className={p.ret >= 0 ? "up" : "down"}><AnimatedNumber value={p.ret} format={(v) => pct(v, 1)} /></b></span>
                        <span>{t("波動")}<b><AnimatedNumber value={p.vol} format={(v) => pct(v, 1)} /></b></span>
                        <span>{t("夏普值")}<b><AnimatedNumber value={p.sharpe ?? 0} format={(v) => v.toFixed(2)} /></b></span>
                        <span>{t("回撤")}<b className="down">{pct(p.max_drawdown, 1)}</b></span>
                      </div>
                    </button>
                  ))}
                </div>
              </>
            )}
            {view === "weights" && (
              <>
                <div className="title-row" style={{ marginTop: "1rem" }}>
                  <label className="muted">
                    {t("比較的策略：")}
                    <select value={focus} onChange={(e) => setFocus(e.target.value)} aria-label={t("比較的策略")}>
                      {data.portfolios.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
                    </select>
                  </label>
                  <span className="muted small-text">{t("也可以在「策略比較」點選卡片或圖上的圓點切換。")}</span>
                </div>
                {focused && weightRows && (
                  <div className="grid2 side-table">
                    <div>
                      <h2>{t("{name}：權重 vs 風險貢獻", { name: focused.name })}</h2>
                      <div className="chart">
                        <ResponsiveContainer width="100%" height={Math.max(220, weightRows.length * 44)}>
                          <BarChart data={weightRows} layout="vertical" margin={{ left: 10, right: 30 }}>
                            <CartesianGrid stroke="var(--grid)" horizontal={false} />
                            <XAxis type="number" unit="%" tick={{ fontSize: 12 }} domain={[0, "auto"]} />
                            <YAxis type="category" dataKey="symbol" width={80} tick={{ fontSize: 12 }} />
                            <Tooltip formatter={(v) => `${Number(v).toFixed(1)}%`} contentStyle={TOOLTIP_STYLE} />
                            <Legend />
                            <Bar dataKey="weight" name={t("資金權重")} fill={STRAT_COLOR[focused.key]} radius={[0, 4, 4, 0]} animationDuration={700} />
                            <Bar dataKey="risk" name={t("風險貢獻")} fill="var(--c3)" fillOpacity={0.6} radius={[0, 4, 4, 0]} animationDuration={700} />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                      <p className="muted small-text">{t("風險貢獻遠大於資金權重的資產，是組合波動的主要來源。")}</p>
                    </div>
                    <div>
                      <h2>{t("調整建議（目前 → {name}）", { name: focused.name })}</h2>
                      {!current ? (
                        <p className="muted">{t("所選商品不在持倉中，無法比較目前配置。")}</p>
                      ) : focused.key === "current" ? (
                        <p className="muted">{t("請選擇其他策略來比較。")}</p>
                      ) : (
                        <div className="table-wrap">
                          <table>
                            <thead><tr><th>{t("代號")}</th><th className="r">{t("目前")}</th><th className="r">{t("目標")}</th><th className="r">{t("調整")}</th>{data.total_value && <th className="r">{t("金額（{currency}）", { currency: data.base_currency })}</th>}</tr></thead>
                            <tbody className="stagger-rows">
                              {data.symbols.map((s) => {
                                const d = focused.weights[s] - (current.weights[s] ?? 0);
                                return (
                                  <tr key={s}>
                                    <td>{s}</td>
                                    <td className="r">{pct(current.weights[s] ?? 0, 1)}</td>
                                    <td className="r">{pct(focused.weights[s], 1)}</td>
                                    <td className={`r ${d > 0.005 ? "up" : d < -0.005 ? "down" : "muted"}`}>{d > 0 ? "+" : ""}{(d * 100).toFixed(1)}%</td>
                                    {data.total_value && <td className="r">{d > 0 ? "+" : ""}{num(d * data.total_value, 0)}</td>}
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </div>
                )}

                <h2>{t("投資組合診斷與建議")}</h2>
                <ul className="signals stagger">{data.advice.map((a) => <li key={a}>{a}</li>)}</ul>

                <h2>{t("各策略權重一覽")}</h2>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr><th>{t("代號")}</th>{data.portfolios.map((p) => <th key={p.key} className="r" style={{ color: STRAT_COLOR[p.key] }}>{p.name}</th>)}</tr>
                    </thead>
                    <tbody>
                      {data.symbols.map((s) => (
                        <tr key={s}>
                          <td>{s}</td>
                          {data.portfolios.map((p) => (
                            <td key={p.key} className="r weight-cell">
                              {pct(p.weights[s], 1)}
                              <GrowBar value={p.weights[s]} color={STRAT_COLOR[p.key]} />
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
            {view === "correlation" && (
              <>
                <h2>{correlationTitle(data.correlation_days)}</h2>
                <p className="muted small-text">{t("越接近 1 代表漲跌越同步，分散效果越小；接近 0 或負值的商品搭配起來，較能降低整體波動。")}</p>
                <CorrelationTable symbols={data.symbols} correlation={data.correlation} />
                <p className="muted small-text">
                  {correlationNote(data.correlation_days)}
                  {t("價格先換算成 {currency}，因此和比較頁的數字可能略有不同。", { currency: data.base_currency })}
                </p>
              </>
            )}
            {view === "backtest" && (
              <>
                <h2>{t("歷史回測（每日再平衡，起點 = 1）")}</h2>
                <div className="chart">
                  <ResponsiveContainer width="100%" height={320}>
                    <LineChart data={data.backtest}>
                      <CartesianGrid stroke="var(--grid)" />
                      <XAxis dataKey="date" minTickGap={50} tick={{ fontSize: 12 }} />
                      <YAxis domain={["auto", "auto"]} width={50} tick={{ fontSize: 12 }} />
                      <Tooltip formatter={(v) => Number(v).toFixed(3)} contentStyle={TOOLTIP_STYLE} />
                      <Legend />
                      {data.portfolios.map((p) => (
                        <Line key={p.key} dataKey={p.key} name={p.name} stroke={STRAT_COLOR[p.key]} dot={false}
                          strokeWidth={p.key === focus ? 3 : 1.5} strokeOpacity={p.key === focus ? 1 : 0.6} animationDuration={900} />
                      ))}
                    </LineChart>
                  </ResponsiveContainer>
                </div>
                <p className="muted small-text">{t("回測使用與最佳化相同的歷史資料（樣本內），結果必然偏樂觀，不代表未來績效。")}</p>
              </>
            )}
          </div>
          <p className="disclaimer">{t("以上配置由數學最佳化自動產生，僅供學習參考，不構成任何投資建議。")}</p>
        </div>
      )}
    </section>
  );
}
