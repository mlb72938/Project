import { t, tk, translated } from "./i18n";

/** 爬蟲工作的名稱（系統狀態、市場概況共用） */
const JOB_LABEL: Record<string, string> = translated({
  market_overview: tk("市場概況"),
  market_news: tk("市場新聞"),
  industry_news: tk("產業新聞"),
  tw_securities: tk("台股證券名稱與收盤價"),
  tw_etf_info: tk("台股 ETF 官方資料與申贖"),
  tw_industry_index: tk("產業類股指數"),
  etf_holdings: tk("ETF 持股張數"),
  tw_chips: tk("三大法人與融資融券"),
  tw_dividends: tk("除權息預告"),
  rating_calibration: tk("評分回測（每週）"),
});

/** symbol_news:2330.TW → 個股新聞（2330.TW） */
export function jobLabel(job: string) {
  const [base, arg] = job.split(":");
  if (base === "symbol_news") return t("個股新聞（{symbol}）", { symbol: arg });
  return JOB_LABEL[job] ?? job;
}
