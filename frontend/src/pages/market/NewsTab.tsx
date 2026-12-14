import { useEffect, useState } from "react";
import { api, type News, tone } from "../../api";
import NewsList from "../../components/NewsList";
import { Segmented, useTabParam } from "../../components/motion";
import { t, tk, tn } from "../../i18n";
import { newsTagLabel } from "../../labels";

type Category = "market" | "industry" | "symbol";
const CATEGORIES: Array<[Category, string]> = [
  ["market", tk("市場新聞")],
  ["industry", tk("產業新聞")],
  ["symbol", tk("個股新聞")],
];
const CATEGORY_KEYS = CATEGORIES.map(([k]) => k);
const PAGE = 20;

export default function NewsTab({ sentiment, onError }: { sentiment: number | null; onError: (message: string) => void }) {
  const [category, setCategory] = useTabParam(CATEGORY_KEYS, "market", "view");
  const [tags, setTags] = useState<Record<string, string[]>>({});
  const [tag, setTag] = useState("");
  const [q, setQ] = useState("");
  const [news, setNews] = useState<News[]>([]);
  const [shown, setShown] = useState(PAGE);

  useEffect(() => {
    api.newsTags().then(setTags).catch(() => {});
  }, []);
  useEffect(() => {
    let stale = false; // 選擇又改變後，忽略較晚回來的舊結果
    setShown(PAGE);
    api.news({ category, tag: tag || undefined, q: q || undefined, limit: 60 })
      .then((n) => !stale && setNews(n))
      .catch((e) => !stale && onError(e.message));
    return () => { stale = true; };
  }, [category, tag, q]);

  return (
    <>
      <div className="title-row" style={{ marginTop: "1rem" }}>
        <Segmented label={tk("新聞類別")} options={CATEGORIES} value={category} onChange={(c) => { setCategory(c); setTag(""); }} />
        <select value={tag} onChange={(e) => setTag(e.target.value)} aria-label={t("新聞標籤")}>
          <option value="">{t("全部標籤")}</option>
          {(tags[category] ?? []).map((tg) => <option key={tg} value={tg}>{newsTagLabel(tg)}</option>)}
        </select>
        <input className="small" placeholder={t("搜尋標題")} aria-label={t("搜尋新聞標題")} onKeyDown={(e) => e.key === "Enter" && setQ((e.target as HTMLInputElement).value.trim())} />
        {sentiment != null && (
          <span className="muted" title={t("近期新聞標題的情緒平均，−1 偏空到 +1 偏多；以關鍵字規則估計，僅供參考")}>
            {tn("整體新聞情緒：{score}", { score: <b className={tone(sentiment)}>{sentiment >= 0 ? "+" : ""}{sentiment.toFixed(2)}</b> })}
            {" "}{t("（{label}）", { label: sentiment > 0.1 ? t("偏多") : sentiment < -0.1 ? t("偏空") : t("中性") })}
          </span>
        )}
      </div>
      <NewsList items={news.slice(0, shown)} />
      {news.length > shown && (
        <button className="ghost more-btn" onClick={() => setShown((n) => n + PAGE)}>
          {t("顯示更多（還有 {n} 則）", { n: news.length - shown })}
        </button>
      )}
    </>
  );
}
