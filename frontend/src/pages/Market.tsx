import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type CrawlRun, type DividendEvent, type EtfFlowRank, type MarketIndicator, type MarketOverview, type News, money, num, pct, signed, tone } from "../api";
import NewsList from "../components/NewsList";
import { SkeletonBlock, Tabs, useTabParam } from "../components/motion";
import Sparkline from "../components/Sparkline";
import { jobLabel, newsTagLabel } from "../labels";
import { ChipRanking, DividendTable } from "../components/TwMarket";
import { fmtDateTime, t, tk, tn, translated } from "../i18n";

const CATEGORY_LABEL: Record<string, string> = translated({
  index: tk("主要指數"),
  rate: tk("利率（殖利率 %）"),
  volatility: tk("波動率"),
  commodity: tk("原物料"),
  fx: tk("匯率"),
  crypto: tk("加密貨幣"),
});
const NEWS_TABS = [
  ["market", tk("市場新聞")],
  ["industry", tk("產業趨勢")],
  ["symbol", tk("個股新聞")],
] as const;
type View = "overview" | "rates" | "sectors" | "tw" | "dividends" | "news";
const VIEWS: Array<[View, string]> = [
  ["overview", tk("總覽")],
  ["rates", tk("國債")],
  ["sectors", tk("產業輪動")],
  ["tw", tk("台股資金")],
  ["dividends", tk("除權息")],
  ["news", tk("新聞")],
];
const VIEW_KEYS = VIEWS.map(([k]) => k);
const NEWS_PAGE = 20;
/** 總覽只列主要天期，全部天期在「國債」分頁（總覽放 14 列在手機上會過長） */
const KEY_RATES = ["UST3M", "UST2Y", "UST5Y", "UST10Y", "UST30Y"];
type Horizon = "change_1w" | "change_1m" | "change_3m" | "change_ytd";
const HORIZONS: Array<[Horizon, string]> = [
  ["change_1w", tk("1 週")],
  ["change_1m", tk("1 月")],
  ["change_3m", tk("3 月")],
  ["change_ytd", tk("今年")],
];

/** 利率的變動是百分點差額，顯示成基點（0.01 個百分點 = 1 bp）；其他是漲跌幅 */
function Change({ value, isRate }: { value: number | null; isRate: boolean }) {
  if (!isRate || value == null) return <td className={`r ${tone(value)}`}>{pct(value)}</td>;
  const bp = Math.round(value * 100);
  return <td className={`r ${bp ? tone(bp) : ""}`}>{signed(bp)} bp</td>;
}

function IndicatorTable({ rows }: { rows: MarketIndicator[] }) {
  const isRate = rows[0]?.category === "rate";
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>{t("名稱")}</th><th className="r">{t("最新")}</th><th className="r">{isRate ? t("日變動") : t("日漲跌")}</th>
            <th className="r">{t("1 月")}</th><th className="r">{t("今年")}</th><th>{t("30 日走勢")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.symbol}>
              <td title={r.symbol}>
                {r.name} {r.data_source === "demo" && <span className="badge">{t("模擬")}</span>}
              </td>
              <td className="r">{num(r.last)}</td>
              <Change value={r.change_1d} isRate={isRate} />
              <Change value={r.change_1m} isRate={isRate} />
              <Change value={r.change_ytd} isRate={isRate} />
              <td>{r.spark && <Sparkline data={r.spark} />}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Market() {
  const [ov, setOv] = useState<MarketOverview | null>(null);
  const [view, setView] = useTabParam(VIEW_KEYS, "overview");
  const [tab, setTab] = useState<string>("market");
  const [newsShown, setNewsShown] = useState(NEWS_PAGE);
  const [tags, setTags] = useState<Record<string, string[]>>({});
  const [tag, setTag] = useState("");
  const [q, setQ] = useState("");
  const [news, setNews] = useState<News[]>([]);
  const [horizon, setHorizon] = useState<Horizon>("change_1m");
  const [runs, setRuns] = useState<CrawlRun[]>([]);
  const [creates, setCreates] = useState<EtfFlowRank[]>([]);
  const [redeems, setRedeems] = useState<EtfFlowRank[]>([]);
  const [dividends, setDividends] = useState<DividendEvent[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const loadOverview = () => {
    api.overview().then(setOv).catch((e) => setError(e.message));
    api.newsTags().then(setTags).catch(() => {});
    api.crawlRuns().then(setRuns).catch(() => {});
    api.etfFlowsTop("create").then(setCreates).catch(() => {});
    api.etfFlowsTop("redeem").then(setRedeems).catch(() => {});
    api.marketDividends(14).then(setDividends).catch(() => {});
  };
  useEffect(loadOverview, []);

  useEffect(() => {
    setNewsShown(NEWS_PAGE);
    api.news({ category: tab, tag: tag || undefined, q: q || undefined, limit: 60 }).then(setNews).catch((e) => setError(e.message));
  }, [tab, tag, q]);

  const triggerCrawl = async () => {
    setMsg(t("已送出爬蟲工作，約 1 分鐘後重新整理即可看到最新資料。"));
    await api.crawl().catch((e) => setError(e.message));
    setTimeout(loadOverview, 30000);
  };

  const grouped = (ov?.indicators ?? []).reduce<Record<string, MarketIndicator[]>>((acc, r) => {
    (acc[r.category] ??= []).push(r);
    return acc;
  }, {});
  const sectors = (grouped.sector ?? [])
    .filter((r) => r[horizon] != null)
    .map((r) => ({ name: r.name, value: (r[horizon] as number) * 100 }))
    .sort((a, b) => b.value - a.value);
  const keyRates = (grouped.rate ?? []).filter((r) => KEY_RATES.includes(r.symbol));
  const lastRun = runs[0];

  return (
    <section>
      <div className="title-row">
        <h1>{t("市場概況")}</h1>
        <span className="muted">
          {ov?.updated_at ? t("更新於 {time}", { time: fmtDateTime(ov.updated_at) }) : t("尚未抓取資料")}
        </span>
        <div className="spacer" />
        <button onClick={triggerCrawl}>{t("立即更新")}</button>
      </div>
      {msg && <p className="info">{msg}</p>}
      {error && <p className="error">{error}</p>}

      <Tabs tabs={VIEWS} value={view} onChange={setView} />
      <div className="tab-panel" key={view}>
        {view === "overview" && (
          <>
            {!ov && !error && <SkeletonBlock height={260} />}
            {ov && ov.highlights.length > 0 && (
              <ul className="signals stagger">{ov.highlights.map((h) => <li key={h}>{h}</li>)}</ul>
            )}
            {ov && ov.indicators.length === 0 && (
              <p className="muted">{t("還沒有市場資料。按「立即更新」，或等待系統每 30 分鐘自動更新。")}</p>
            )}
            <div className="grid2 stagger">
              {Object.keys(CATEGORY_LABEL)
                .filter((c) => grouped[c]?.length)
                .map((c) => (
                  <div key={c}>
                    <h2>{CATEGORY_LABEL[c]}</h2>
                    <IndicatorTable rows={c === "rate" && keyRates.length ? keyRates : grouped[c]} />
                    {c === "rate" && keyRates.length < grouped[c].length && keyRates.length > 0 && (
                      <button className="ghost" onClick={() => setView("rates")}>{t("查看全部 {n} 個天期", { n: grouped[c].length })}</button>
                    )}
                  </div>
                ))}
            </div>
            {lastRun && (
              <p className="muted small-text">
                {t("最近更新：{job}", { job: jobLabel(lastRun.job) })} · {lastRun.status === "success" ? t("成功") : lastRun.status === "partial" ? t("部分完成") : lastRun.status === "failed" ? t("失敗") : t("執行中")} ·
                {" "}{fmtDateTime(lastRun.started_at)} · {t("新增 {n} 筆", { n: lastRun.items })}
                {lastRun.error && ` · ${lastRun.error.slice(0, 120)}`}
              </p>
            )}
          </>
        )}

        {view === "rates" && (
          <>
            <h2>{t("美國國債殖利率（%）")}</h2>
            {!ov && !error && <SkeletonBlock height={260} />}
            {ov && !grouped.rate && <p className="muted">{t("還沒有殖利率資料，等待系統下次更新。")}</p>}
            {grouped.rate && <IndicatorTable rows={grouped.rate} />}
            <p className="muted small-text">{t("美國財政部每個交易日公布一次（美東時間下午），是收盤殖利率，不是盤中報價。")}{t("變動以基點（bp）表示，1 bp = 0.01 個百分點。")}</p>
          </>
        )}

        {view === "sectors" && (
          sectors.length === 0 ? <p className="muted">{t("還沒有類股 ETF 的報酬資料。")}</p> : (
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
          )
        )}

        {view === "tw" && (
          <>
            {creates.length > 0 || redeems.length > 0 ? (
              <>
                <h2>{t("台股 ETF 申贖排行（{date}）", { date: (creates[0] ?? redeems[0]).date })}</h2>
                <div className="grid2">
                  <FlowTable title={t("淨申購")} rows={creates} />
                  <FlowTable title={t("淨買回")} rows={redeems} />
                </div>
                <p className="muted small-text">{t("依已發行單位數的當日增減換算（1 張 = 1,000 單位），金額 ≈ 張數 × 淨值。資料來源：證交所 MIS。")}</p>
              </>
            ) : (
              <p className="muted">{t("還沒有 ETF 申贖資料，收盤後爬蟲會抓取。")}</p>
            )}
            <ChipRanking />
          </>
        )}

        {view === "dividends" && (
          dividends.length === 0 ? <p className="muted">{t("近兩週沒有除權息預告。")}</p> : (
            <>
              <h2>{t("近兩週除權息")}</h2>
              <DividendTable events={dividends} />
              <p className="muted small-text">{t("來源：證交所、櫃買中心除權息預告表（含 ETF 收益分配）；現金股利公告前顯示「未公告」。持倉的除權息與預估可領金額在「投資組合」。")}</p>
            </>
          )
        )}

        {view === "news" && (
          <>
            <div className="title-row" style={{ marginTop: "1rem" }}>
              <div className="segmented">
                {NEWS_TABS.map(([k, l]) => (
                  <button key={k} className={k === tab ? "active" : ""} onClick={() => { setTab(k); setTag(""); }}>{t(l)}</button>
                ))}
              </div>
              <select value={tag} onChange={(e) => setTag(e.target.value)} aria-label={t("新聞標籤")}>
                <option value="">{t("全部標籤")}</option>
                {(tags[tab] ?? []).map((tg) => <option key={tg} value={tg}>{newsTagLabel(tg)}</option>)}
              </select>
              <input className="small" placeholder={t("搜尋標題")} aria-label={t("搜尋新聞標題")} onKeyDown={(e) => e.key === "Enter" && setQ((e.target as HTMLInputElement).value.trim())} />
              {ov?.news_sentiment != null && (
                <span className="muted" title={t("近期新聞標題的情緒平均，−1 偏空到 +1 偏多；以關鍵字規則估計，僅供參考")}>
                  {tn("整體新聞情緒：{score}", { score: <b className={tone(ov.news_sentiment)}>{ov.news_sentiment >= 0 ? "+" : ""}{ov.news_sentiment.toFixed(2)}</b> })}
                  {" "}{t("（{label}）", { label: ov.news_sentiment > 0.1 ? t("偏多") : ov.news_sentiment < -0.1 ? t("偏空") : t("中性") })}
                </span>
              )}
            </div>
            <NewsList items={news.slice(0, newsShown)} />
            {news.length > newsShown && (
              <button className="ghost more-btn" onClick={() => setNewsShown((n) => n + NEWS_PAGE)}>
                {t("顯示更多（還有 {n} 則）", { n: news.length - newsShown })}
              </button>
            )}
          </>
        )}
      </div>
    </section>
  );
}

function FlowTable({ title, rows }: { title: string; rows: EtfFlowRank[] }) {
  return (
    <div className="table-wrap">
      <table className="flow-rank">
        <thead><tr><th>{title}</th><th>{t("名稱")}</th><th className="r">{t("張數")}</th><th className="r">{t("金額")}</th><th className="r">{t("占已發行")}</th></tr></thead>
        <tbody className="stagger-rows">
          {rows.length === 0 && <tr><td colSpan={5} className="muted">{t("無")}</td></tr>}
          {rows.map((r) => (
            <tr key={r.code}>
              <td className="mono">{r.code}</td>
              <td className="ellipsis">{r.name}</td>
              <td className={`r ${tone(r.lots_change)}`}>{signed(r.lots_change)}</td>
              <td className="r">{money(r.amount)}</td>
              <td className="r muted">{pct(r.change_pct, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
