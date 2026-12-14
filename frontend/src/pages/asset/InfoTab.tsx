import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type EtfProfile, type Expectations, type News, num, pct } from "../../api";
import NewsList from "../../components/NewsList";
import { GrowBar, Segmented, Skeleton, useTabParam } from "../../components/motion";
import { t, tk, translated } from "../../i18n";

const EXP_LABEL: Record<string, string> = translated({
  currentPrice: tk("現價"), targetMeanPrice: tk("目標價（平均）"), targetMedianPrice: tk("目標價（中位數）"),
  targetHighPrice: tk("目標價（最高）"), targetLowPrice: tk("目標價（最低）"), recommendationKey: tk("綜合評等"),
  recommendationMean: tk("評等分數（1 強買～5 賣出）"), numberOfAnalystOpinions: tk("分析師人數"),
  trailingPE: tk("本益比（近四季）"), forwardPE: tk("預估本益比"), trailingEps: tk("EPS（近四季）"), forwardEps: tk("預估 EPS"),
  pegRatio: "PEG", priceToBook: tk("股價淨值比"), dividendYield: tk("殖利率"), earningsGrowth: tk("盈餘成長率"),
  revenueGrowth: tk("營收成長率"), marketCap: tk("市值"), earningsDate: tk("下次財報日"), epsEstimateAvg: tk("本季 EPS 預估（平均）"),
  epsEstimateHigh: tk("本季 EPS 預估（高）"), epsEstimateLow: tk("本季 EPS 預估（低）"), revenueEstimateAvg: tk("本季營收預估"),
});
const REC_LABEL: Record<string, string> = translated({
  strong_buy: tk("強力買進"), buy: tk("買進"), hold: tk("持有"), underperform: tk("表現落後"), sell: tk("賣出"), none: "—",
});

function fmtExp(key: string, v: unknown): string {
  if (v == null) return "—";
  if (key === "recommendationKey") return REC_LABEL[String(v)] ?? String(v);
  if (Array.isArray(v)) return v.join(t("、"));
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

type View = "news" | "expectations" | "holdings";
const VIEW_KEYS: View[] = ["news", "expectations", "holdings"];

export default function InfoTab({ symbol, lastClose }: { symbol: string; lastClose: number | null }) {
  const [exp, setExp] = useState<Expectations | null | undefined>(undefined);
  const [news, setNews] = useState<News[] | null>(null);
  const [etf, setEtf] = useState<EtfProfile | null>(null);
  const [view, setView] = useTabParam(VIEW_KEYS, "news", "view");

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

  const options: Array<[View, string]> = [
    ["news", tk("相關新聞")],
    ["expectations", tk("分析師預期")],
    ...(etf ? [["holdings", tk("ETF 成分股")] as [View, string]] : []),
  ];
  // 不是 ETF（或還沒確認）時沒有成分股可看
  const current = view === "holdings" && !etf ? "news" : view;

  return (
    <>
      <div className="title-row" style={{ marginTop: "1rem" }}>
        <Segmented label={tk("新聞與基本面的內容")} options={options} value={current} onChange={setView} />
        <div className="spacer" />
        {current === "news" && <button className="ghost" onClick={crawlNews}>{t("抓取最新新聞")}</button>}
        {current === "holdings" && <Link to="/etf">{t("與其他 ETF 比較 →")}</Link>}
      </div>
      {current === "news" && (news === null ? (
        <div className="stack">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} height={40} />)}</div>
      ) : (
        <NewsList items={news} empty={t("尚無新聞，按「抓取最新新聞」立即爬取。")} />
      ))}
      {current === "expectations" && (
        <>
          <h2>{t("市場預期（分析師）")}{exp?.data_source === "demo" && <span className="badge">{t("模擬")}</span>}</h2>
          {exp === undefined ? (
            <div className="stack">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} height={18} />)}</div>
          ) : entries.length === 0 ? (
            <p className="muted">{t("此商品沒有分析師預期資料（ETF、加密貨幣通常沒有）。")}</p>
          ) : (
            <div className="table-wrap">
              <table>
                <tbody className="stagger-rows">
                  {upside != null && (
                    <tr><th>{t("平均目標價潛在空間")}</th><td className={`r ${upside >= 0 ? "up" : "down"}`}>{(upside * 100).toFixed(1)}%</td></tr>
                  )}
                  {entries.map(([k, v]) => (
                    <tr key={k}><th>{EXP_LABEL[k]}</th><td className="r">{fmtExp(k, v)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
      {current === "holdings" && etf && (
        <div className="panel">
          <div className="factor-head">
            <h3 style={{ margin: 0 }}>{t("ETF 成分股（前十大，占 {pct}）", { pct: pct(etf.top10_weight, 1) })}</h3>
            {etf.data_source === "demo" && <span className="badge">{t("模擬")}</span>}
          </div>
          <p className="muted small-text">{etf.name} · {etf.family} · {t("內扣費用 {pct}", { pct: pct(etf.expense_ratio, 2) })}</p>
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
    </>
  );
}
