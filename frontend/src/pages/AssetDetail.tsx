import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Area, Bar, CartesianGrid, Cell, ComposedChart, Line, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, type Analysis, type Expectations, type IndicatorPoint, type News, type Period, num } from "../api";
import MetricCards from "../components/MetricCards";
import NewsList from "../components/NewsList";
import PeriodPicker from "../components/PeriodPicker";

type Key = keyof IndicatorPoint;
const TOOLTIP_STYLE = { background: "var(--panel)", border: "1px solid var(--border)" };

// 主圖疊加線
const OVERLAYS: Array<{ id: string; label: string; keys: Array<[Key, string, string]> }> = [
  { id: "sma", label: "SMA 20/60", keys: [["sma20", "SMA20", "var(--c2)"], ["sma60", "SMA60", "var(--c4)"]] },
  { id: "ema", label: "EMA 12/26", keys: [["ema12", "EMA12", "var(--c5)"], ["ema26", "EMA26", "var(--c6)"]] },
  { id: "bb", label: "布林通道", keys: [] },
];

// 副圖指標
interface Panel {
  id: string;
  label: string;
  desc: string;
  lines: Array<[Key, string, string]>;
  bar?: Key;
  refs?: number[];
  domain?: [number, number];
}
const PANELS: Panel[] = [
  { id: "volume", label: "成交量", desc: "每日成交量", lines: [], bar: "volume" },
  { id: "rsi", label: "RSI(14)", desc: "相對強弱指標：>70 超買、<30 超賣", lines: [["rsi14", "RSI", "var(--c1)"]], refs: [30, 70], domain: [0, 100] },
  { id: "kd", label: "KD(9,3,3)", desc: "隨機指標：K 穿越 D 為交叉訊號，>80 高檔、<20 低檔", lines: [["k", "K", "var(--c1)"], ["d", "D", "var(--c2)"]], refs: [20, 80], domain: [0, 100] },
  { id: "macd", label: "MACD", desc: "EMA12 − EMA26 與其 9 日訊號線，柱狀體為差值", lines: [["macd", "MACD", "var(--c1)"], ["macd_signal", "訊號線", "var(--c2)"]], bar: "macd_hist", refs: [0] },
  { id: "willr", label: "威廉 %R(14)", desc: ">−20 超買、<−80 超賣", lines: [["willr14", "%R", "var(--c3)"]], refs: [-80, -20], domain: [-100, 0] },
  { id: "cci", label: "CCI(20)", desc: "商品通道指標：>100 強勢、<−100 弱勢", lines: [["cci20", "CCI", "var(--c5)"]], refs: [-100, 100] },
  { id: "adx", label: "ADX / DI(14)", desc: "ADX>25 代表趨勢明確；+DI>−DI 為上升趨勢", lines: [["adx14", "ADX", "var(--c1)"], ["plus_di", "+DI", "var(--up)"], ["minus_di", "−DI", "var(--down)"]], refs: [25] },
  { id: "atr", label: "ATR(14)", desc: "平均真實波幅：衡量價格波動大小，常用於設定停損", lines: [["atr14", "ATR", "var(--c6)"]] },
  { id: "obv", label: "OBV", desc: "能量潮：漲日加量、跌日減量的累積，觀察量價背離", lines: [["obv", "OBV", "var(--c4)"]] },
  { id: "mfi", label: "MFI(14)", desc: "資金流量指標（含成交量的 RSI）：>80 過熱、<20 過冷", lines: [["mfi14", "MFI", "var(--c7)"]], refs: [20, 80], domain: [0, 100] },
  { id: "roc", label: "ROC(12)", desc: "變動率：與 12 日前相比的漲跌幅 (%)", lines: [["roc12", "ROC", "var(--c8)"]], refs: [0] },
  { id: "bias", label: "乖離率(20)", desc: "收盤價偏離 20 日均線的百分比", lines: [["bias20", "BIAS", "var(--c3)"]], refs: [0] },
];

const EXP_LABEL: Record<string, string> = {
  currentPrice: "現價", targetMeanPrice: "目標價（平均）", targetMedianPrice: "目標價（中位數）",
  targetHighPrice: "目標價（最高）", targetLowPrice: "目標價（最低）", recommendationKey: "綜合評等",
  recommendationMean: "評等分數（1 強買～5 賣出）", numberOfAnalystOpinions: "分析師人數",
  trailingPE: "本益比（近四季）", forwardPE: "預估本益比", trailingEps: "EPS（近四季）", forwardEps: "預估 EPS",
  pegRatio: "PEG", priceToBook: "股價淨值比", dividendYield: "殖利率", earningsGrowth: "盈餘成長率",
  revenueGrowth: "營收成長率", marketCap: "市值", earningsDate: "下次財報日", epsEstimateAvg: "本季 EPS 預估（平均）",
  epsEstimateHigh: "本季 EPS 預估（高）", epsEstimateLow: "本季 EPS 預估（低）", revenueEstimateAvg: "本季營收預估",
};
const REC_LABEL: Record<string, string> = {
  strong_buy: "強力買進", buy: "買進", hold: "持有", underperform: "表現落後", sell: "賣出", none: "—",
};

function fmtExp(key: string, v: unknown): string {
  if (v == null) return "—";
  if (key === "recommendationKey") return REC_LABEL[String(v)] ?? String(v);
  if (Array.isArray(v)) return v.join("、");
  if (typeof v === "number") {
    if (key === "dividendYield") return `${v.toFixed(2)}%`; // yfinance 已是百分比
    if (key === "earningsGrowth" || key === "revenueGrowth") return `${(v * 100).toFixed(2)}%`;
    if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(2)} B`;
    if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(2)} M`;
    return num(v);
  }
  return String(v);
}

function IndicatorPanel({ panel, data }: { panel: Panel; data: IndicatorPoint[] }) {
  return (
    <div>
      <h2 title={panel.desc}>{panel.label} <small className="muted">{panel.desc}</small></h2>
      <div className="chart">
        <ResponsiveContainer width="100%" height={180}>
          <ComposedChart data={data} syncId="asset">
            <CartesianGrid stroke="var(--grid)" />
            <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 11 }} />
            <YAxis domain={panel.domain ?? ["auto", "auto"]} width={60} tick={{ fontSize: 11 }}
              tickFormatter={(v: number) => (Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(0)}M` : String(Math.round(v * 100) / 100))} />
            <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => num(Number(v))} />
            {panel.refs?.map((y) => <ReferenceLine key={y} y={y} stroke="var(--muted)" strokeDasharray="4 4" />)}
            {panel.bar && (
              <Bar dataKey={panel.bar} name={panel.label} fill="var(--c3)" isAnimationActive={false}>
                {panel.bar === "macd_hist" &&
                  data.map((p, i) => <Cell key={i} fill={(p.macd_hist ?? 0) >= 0 ? "var(--up)" : "var(--down)"} />)}
              </Bar>
            )}
            {panel.lines.map(([k, name, color]) => (
              <Line key={k} dataKey={k} name={name} stroke={color} dot={false} isAnimationActive={false} />
            ))}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

const loadPrefs = (key: string, fallback: string[]) => {
  try {
    const v = localStorage.getItem(key);
    return v ? (JSON.parse(v) as string[]) : fallback;
  } catch {
    return fallback;
  }
};
const savePrefs = (key: string, v: string[]) => {
  try {
    localStorage.setItem(key, JSON.stringify(v));
  } catch {
    /* ignore */
  }
};

export default function AssetDetail() {
  const { symbol = "" } = useParams();
  const [period, setPeriod] = useState<Period>("1y");
  const [benchmark, setBenchmark] = useState("");
  const [data, setData] = useState<Analysis | null>(null);
  const [exp, setExp] = useState<Expectations | null>(null);
  const [news, setNews] = useState<News[]>([]);
  const [overlays, setOverlays] = useState<string[]>(() => loadPrefs("fa_overlays", ["sma", "bb"]));
  const [panels, setPanels] = useState<string[]>(() => loadPrefs("fa_panels", ["volume", "rsi", "kd", "macd"]));
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
    api.analysis(symbol, period, benchmark || undefined).then(setData).catch((e) => setError(e.message));
  }, [symbol, period, benchmark]);

  useEffect(() => {
    api.expectations(symbol).then(setExp).catch(() => setExp(null));
    api.news({ category: "symbol", tag: symbol, limit: 15 }).then(setNews).catch(() => setNews([]));
  }, [symbol]);

  const toggle = (list: string[], set: (v: string[]) => void, key: string, id: string) => {
    const next = list.includes(id) ? list.filter((x) => x !== id) : [...list, id];
    set(next);
    savePrefs(key, next);
  };

  const crawlNews = async () => {
    await api.crawl(symbol);
    setTimeout(() => api.news({ category: "symbol", tag: symbol, limit: 15 }).then(setNews), 8000);
  };

  const series = data?.series.map((p) => ({
    ...p,
    bb: p.bb_lower != null && p.bb_upper != null ? [p.bb_lower, p.bb_upper] : null,
  }));
  const expEntries = exp ? Object.entries(exp.data).filter(([k]) => k in EXP_LABEL) : [];
  const upside =
    exp && typeof exp.data.targetMeanPrice === "number" && data
      ? (exp.data.targetMeanPrice as number) / data.metrics.last_close - 1
      : null;

  return (
    <section>
      <p><Link to="/">← 返回觀察清單</Link></p>
      <div className="title-row">
        <h1>{symbol}</h1>
        {data?.data_source === "demo" && <span className="badge">模擬資料</span>}
        <div className="spacer" />
        <input className="small" placeholder="Beta 基準（如 SPY）"
          onKeyDown={(e) => e.key === "Enter" && setBenchmark((e.target as HTMLInputElement).value.trim())} />
        <PeriodPicker value={period} onChange={setPeriod} />
      </div>
      {error && <p className="error">{error}</p>}
      {data && series && (
        <>
          <MetricCards m={data.metrics} />
          {data.signals.length > 0 && (
            <ul className="signals">{data.signals.map((s) => <li key={s}>{s}</li>)}</ul>
          )}

          <div className="title-row" style={{ marginTop: "1.5rem" }}>
            <h2 style={{ margin: 0 }}>價格走勢</h2>
            <div className="chips">
              {OVERLAYS.map((o) => (
                <button key={o.id} className={`chip ${overlays.includes(o.id) ? "active" : ""}`}
                  onClick={() => toggle(overlays, setOverlays, "fa_overlays", o.id)}>{o.label}</button>
              ))}
            </div>
          </div>
          <div className="chart">
            <ResponsiveContainer width="100%" height={360}>
              <ComposedChart data={series} syncId="asset">
                <CartesianGrid stroke="var(--grid)" />
                <XAxis dataKey="date" minTickGap={40} tick={{ fontSize: 12 }} />
                <YAxis domain={["auto", "auto"]} tick={{ fontSize: 12 }} width={60} />
                <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(v) => (Array.isArray(v) ? v.map((x) => num(Number(x))).join(" ~ ") : num(Number(v)))} />
                {overlays.includes("bb") && (
                  <Area dataKey="bb" name="布林通道" stroke="none" fill="var(--c3)" fillOpacity={0.15} isAnimationActive={false} />
                )}
                <Line dataKey="close" name="收盤" stroke="var(--c1)" dot={false} strokeWidth={2} isAnimationActive={false} />
                {OVERLAYS.filter((o) => overlays.includes(o.id)).flatMap((o) =>
                  o.keys.map(([k, name, color]) => (
                    <Line key={k} dataKey={k} name={name} stroke={color} dot={false} isAnimationActive={false} />
                  )),
                )}
              </ComposedChart>
            </ResponsiveContainer>
          </div>

          <h2>技術指標</h2>
          <div className="chips">
            {PANELS.map((p) => (
              <button key={p.id} title={p.desc} className={`chip ${panels.includes(p.id) ? "active" : ""}`}
                onClick={() => toggle(panels, setPanels, "fa_panels", p.id)}>{p.label}</button>
            ))}
          </div>
          <div className="grid2">
            {PANELS.filter((p) => panels.includes(p.id)).map((p) => (
              <IndicatorPanel key={p.id} panel={p} data={data.series} />
            ))}
          </div>
        </>
      )}

      <div className="grid2" style={{ marginTop: "1rem" }}>
        <div>
          <h2>
            市場預期（分析師）{exp?.data_source === "demo" && <span className="badge">模擬</span>}
          </h2>
          {expEntries.length === 0 ? (
            <p className="muted">此商品沒有分析師預期資料（ETF、加密貨幣通常沒有）。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <tbody>
                  {upside != null && (
                    <tr><th>平均目標價潛在空間</th><td className={`r ${upside >= 0 ? "up" : "down"}`}>{(upside * 100).toFixed(1)}%</td></tr>
                  )}
                  {expEntries.map(([k, v]) => (
                    <tr key={k}><th>{EXP_LABEL[k]}</th><td className="r">{fmtExp(k, v)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div>
          <div className="title-row" style={{ margin: "1.5rem 0 .5rem" }}>
            <h2 style={{ margin: 0 }}>相關新聞</h2>
            <div className="spacer" />
            <button className="ghost" onClick={crawlNews}>抓取最新新聞</button>
          </div>
          <NewsList items={news} empty="尚無新聞，按「抓取最新新聞」立即爬取。" />
        </div>
      </div>
    </section>
  );
}
