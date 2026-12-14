import { getLang, t, tk, translated } from "./i18n";

/** 爬蟲工作的名稱（系統狀態、市場概況共用） */
const JOB_LABEL: Record<string, string> = translated({
  market_overview: tk("市場概況"),
  treasury_yields: tk("美國國債殖利率"),
  watched_prices: tk("觀察清單與持倉行情"),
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

/** 新聞標籤：後端以中文存放並用來篩選，只在顯示時翻譯（個股代號原樣） */
const NEWS_TAG_LABEL: Record<string, string> = translated({
  台股: tk("台股"), // i18n-ignore
  美股: tk("美股"), // i18n-ignore
  日股: tk("日股"), // i18n-ignore
  總經: tk("總經"), // i18n-ignore
  半導體: tk("半導體"), // i18n-ignore
  電動車: tk("電動車"), // i18n-ignore
  金融: tk("金融"), // i18n-ignore
  生技醫療: tk("生技醫療"), // i18n-ignore
  能源: tk("能源"), // i18n-ignore
  航運: tk("航運"), // i18n-ignore
});

export function newsTagLabel(tag: string) {
  return NEWS_TAG_LABEL[tag] ?? tag;
}

/** 證交所「基金類型」（例如「國內成分證券指數股票型基金」）→ 簡短說明；中文介面顯示原文 */
const ETF_CATEGORY: [string, string][] = [
  ["主動", tk("主動式 ETF")], // i18n-ignore
  ["連結", tk("連結式 ETF")], // i18n-ignore
  ["境外", tk("境外 ETF")], // i18n-ignore
  ["平衡", tk("平衡型 ETF")], // i18n-ignore
  ["槓桿", tk("槓桿／反向 ETF")], // i18n-ignore
  ["反向", tk("槓桿／反向 ETF")], // i18n-ignore
  ["債", tk("債券 ETF")], // i18n-ignore
  ["期貨", tk("期貨 ETF")], // i18n-ignore
  ["國外", tk("國外股票 ETF")], // i18n-ignore
  ["國內", tk("國內股票 ETF")], // i18n-ignore
];

export function etfCategoryLabel(category: string) {
  if (getLang() === "zh-TW") return category;
  const hit = ETF_CATEGORY.find(([k]) => category.includes(k));
  return hit ? t(hit[1]) : category;
}

/** symbol_news:2330.TW → 個股新聞（2330.TW） */
export function jobLabel(job: string) {
  const [base, arg] = job.split(":");
  if (base === "symbol_news") return t("個股新聞（{symbol}）", { symbol: arg });
  return JOB_LABEL[job] ?? job;
}
