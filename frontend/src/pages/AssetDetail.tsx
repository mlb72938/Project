import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Analysis, type Period } from "../api";
import MetricCards from "../components/MetricCards";
import PeriodPicker from "../components/PeriodPicker";
import { SkeletonBlock, SkeletonCards, Tabs, useTabParam } from "../components/motion";
import { ChipsPanel, isTwSymbol } from "../components/TwMarket";
import InfoTab from "./asset/InfoTab";
import RatingTab from "./asset/RatingTab";
import RiskTab from "./asset/RiskTab";
import TechnicalTab from "./asset/TechnicalTab";
import { t, tk } from "../i18n";

type Tab = "technical" | "risk" | "rating" | "chips" | "info";
const TABS: Array<[Tab, string]> = [
  ["technical", tk("技術分析")],
  ["risk", tk("風險分析")],
  ["rating", tk("綜合評價")],
  ["info", tk("預期與新聞")],
];
// 台股另有籌碼分頁（三大法人、融資融券）
const TW_TABS: Array<[Tab, string]> = [...TABS.slice(0, 3), ["chips", tk("籌碼")], TABS[3]];

export default function AssetDetail() {
  const { symbol = "" } = useParams();
  const [period, setPeriod] = useState<Period>("1y");
  const [benchmark, setBenchmark] = useState("");
  // 查詢成功的基準才傳給風險分頁：打錯代號時兩邊都維持原本的基準
  const [appliedBenchmark, setAppliedBenchmark] = useState("");
  const [data, setData] = useState<Analysis | null>(null);
  const tabs = isTwSymbol(symbol) ? TW_TABS : TABS;
  const [tab, setTab] = useTabParam(tabs.map(([k]) => k), "technical");
  const [error, setError] = useState("");

  useEffect(() => {
    let stale = false; // 選擇又改變後，忽略較晚回來的舊結果
    setError("");
    api.analysis(symbol, period, benchmark || undefined)
      .then((d) => {
        if (stale) return;
        setData(d);
        setAppliedBenchmark(benchmark);
      })
      .catch((e) => !stale && setError(e.message));
    return () => { stale = true; };
  }, [symbol, period, benchmark]);

  return (
    <section>
      <p><Link to="/">{t("← 返回觀察清單")}</Link></p>
      <div className="title-row">
        <h1>{symbol}</h1>
        {data?.data_source === "demo" && <span className="badge">{t("模擬資料")}</span>}
        <div className="spacer" />
        <input className="small" placeholder={t("Beta 基準（如 SPY）")}
          onKeyDown={(e) => e.key === "Enter" && setBenchmark((e.target as HTMLInputElement).value.trim())} />
        <PeriodPicker value={period} onChange={setPeriod} />
      </div>
      {error && <p className="error">{error}</p>}
      {data ? <MetricCards m={data.metrics} /> : !error && <SkeletonCards count={10} />}

      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      <div className="tab-panel" key={tab}>
        {tab === "technical" && (data ? <TechnicalTab data={data} /> : <SkeletonBlock height={360} />)}
        {tab === "risk" && <RiskTab symbol={symbol} from={data?.series[0]?.date} benchmark={appliedBenchmark} />}
        {tab === "rating" && <RatingTab symbol={symbol} />}
        {tab === "chips" && <ChipsPanel symbol={symbol} />}
        {tab === "info" && <InfoTab symbol={symbol} lastClose={data?.metrics.last_close ?? null} />}
      </div>
    </section>
  );
}
