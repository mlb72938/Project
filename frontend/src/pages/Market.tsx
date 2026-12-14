import { useEffect, useState } from "react";
import { api, type MarketOverview } from "../api";
import { SkeletonBlock, Tabs, useTabParam } from "../components/motion";
import { fmtDateTime, t, tk } from "../i18n";
import NewsTab from "./market/NewsTab";
import OverviewTab from "./market/OverviewTab";
import TwTab from "./market/TwTab";
import UsTab from "./market/UsTab";

type View = "overview" | "us" | "tw" | "news";
const VIEWS: Array<[View, string]> = [
  ["overview", tk("總覽")],
  ["us", tk("美國市場")],
  ["tw", tk("台股市場")],
  ["news", tk("新聞")],
];
const VIEW_KEYS = VIEWS.map(([k]) => k);

export default function Market() {
  const [ov, setOv] = useState<MarketOverview | null>(null);
  const [view, setView] = useTabParam(VIEW_KEYS, "overview");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const loadOverview = () => {
    api.overview().then(setOv).catch((e) => setError(e.message));
  };
  useEffect(loadOverview, []);

  const triggerCrawl = async () => {
    setMsg(t("已送出爬蟲工作，約 1 分鐘後重新整理即可看到最新資料。"));
    await api.crawl().catch((e) => setError(e.message));
    setTimeout(loadOverview, 30000);
  };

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
        {!ov && !error && (view === "overview" || view === "us") && <SkeletonBlock height={260} />}
        {view === "overview" && ov && <OverviewTab ov={ov} onAllRates={() => setView("us")} />}
        {view === "us" && ov && <UsTab ov={ov} />}
        {view === "tw" && <TwTab />}
        {view === "news" && <NewsTab sentiment={ov?.news_sentiment ?? null} onError={setError} />}
      </div>
    </section>
  );
}
