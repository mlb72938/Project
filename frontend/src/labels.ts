/** 爬蟲工作的中文名稱（系統狀態、市場概況共用） */
const JOB_LABEL: Record<string, string> = {
  market_overview: "市場概況",
  market_news: "市場新聞",
  industry_news: "產業新聞",
  tw_securities: "台股證券名稱與收盤價",
  tw_etf_info: "台股 ETF 官方資料與申贖",
  tw_industry_index: "產業類股指數",
  etf_holdings: "ETF 持股張數",
  tw_chips: "三大法人與融資融券",
  tw_dividends: "除權息預告",
  rating_calibration: "評分回測（每週）",
};

/** symbol_news:2330.TW → 個股新聞（2330.TW） */
export function jobLabel(job: string) {
  const [base, arg] = job.split(":");
  if (base === "symbol_news") return `個股新聞（${arg}）`;
  return JOB_LABEL[job] ?? job;
}
