import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type EtfProfile, type Expectations, type News, num, pct } from "../../api";
import NewsList from "../../components/NewsList";
import { GrowBar, Skeleton } from "../../components/motion";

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
    if (key === "numberOfAnalystOpinions") return num(v, 0); // 人數是整數
    if (key === "dividendYield") return `${v.toFixed(2)}%`; // yfinance 已是百分比
    if (key === "earningsGrowth" || key === "revenueGrowth") return `${(v * 100).toFixed(2)}%`;
    if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(2)} B`;
    if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(2)} M`;
    return num(v);
  }
  return String(v);
}


export default function InfoTab({ symbol, lastClose }: { symbol: string; lastClose: number | null }) {
  const [exp, setExp] = useState<Expectations | null | undefined>(undefined);
  const [news, setNews] = useState<News[] | null>(null);
  const [etf, setEtf] = useState<EtfProfile | null>(null);

  useEffect(() => {
    setExp(undefined);
    setNews(null);
    api.expectations(symbol).then(setExp).catch(() => setExp(null));
    api.news({ category: "symbol", tag: symbol, limit: 20 }).then(setNews).catch(() => setNews([]));
    setEtf(null);
    api.etf(symbol).then(setEtf).catch(() => setEtf(null)); // 不是 ETF 時回 404，忽略即可
  }, [symbol]);

  const crawlNews = async () => {
    await api.crawl(symbol);
    setTimeout(() => api.news({ category: "symbol", tag: symbol, limit: 20 }).then(setNews), 8000);
  };

  const entries = exp ? Object.entries(exp.data).filter(([k]) => k in EXP_LABEL) : [];
  const target = exp?.data.targetMeanPrice;
  const upside = typeof target === "number" && lastClose ? target / lastClose - 1 : null;

  return (
    <>
    {etf && (
      <div className="panel" style={{ marginBottom: "1rem" }}>
        <div className="factor-head">
          <h3 style={{ margin: 0 }}>ETF 成分股（前十大，占 {pct(etf.top10_weight, 1)}）</h3>
          {etf.data_source === "demo" && <span className="badge">模擬</span>}
          <span className="spacer" />
          <Link to="/etf">與其他 ETF 比較 →</Link>
        </div>
        <p className="muted small-text">{etf.name} · {etf.family} · 內扣費用 {pct(etf.expense_ratio, 2)}</p>
        <div className="holdings-list" style={{ marginTop: ".5rem" }}>
          {etf.holdings.map((h) => (
            <div key={h.symbol} className="holding-row">
              <Link className="mono" to={`/symbol/${encodeURIComponent(h.symbol)}`}>{h.symbol}</Link>
              <span className="muted ellipsis">{h.name}</span>
              <span className="r">{pct(h.weight, 2)}</span>
              <GrowBar value={h.weight} max={Math.max(...etf.holdings.map((x) => x.weight))} />
            </div>
          ))}
        </div>
      </div>
    )}
    <div className="grid2">
      <div>
        <h2>市場預期（分析師）{exp?.data_source === "demo" && <span className="badge">模擬</span>}</h2>
        {exp === undefined ? (
          <div className="stack">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} height={18} />)}</div>
        ) : entries.length === 0 ? (
          <p className="muted">此商品沒有分析師預期資料（ETF、加密貨幣通常沒有）。</p>
        ) : (
          <div className="table-wrap">
            <table>
              <tbody className="stagger-rows">
                {upside != null && (
                  <tr><th>平均目標價潛在空間</th><td className={`r ${upside >= 0 ? "up" : "down"}`}>{(upside * 100).toFixed(1)}%</td></tr>
                )}
                {entries.map(([k, v]) => (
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
        {news === null ? (
          <div className="stack">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} height={40} />)}</div>
        ) : (
          <NewsList items={news} empty="尚無新聞，按「抓取最新新聞」立即爬取。" />
        )}
      </div>
    </div>
    </>
  );
}
