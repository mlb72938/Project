import { t } from "../i18n";
import type { News } from "../api";
import { newsTagLabel } from "../labels";

export function sentimentLabel(s: number) {
  if (s > 0.1) return { text: t("偏多"), cls: "up" };
  if (s < -0.1) return { text: t("偏空"), cls: "down" };
  return { text: t("中性"), cls: "muted" };
}

function timeAgo(iso: string | null) {
  if (!iso) return "";
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 60) return t("{n} 分鐘前", { n: Math.max(mins, 0) });
  if (mins < 60 * 24) return t("{n} 小時前", { n: Math.round(mins / 60) });
  return t("{n} 天前", { n: Math.round(mins / 1440) });
}

export default function NewsList({ items, empty }: { items: News[]; empty?: string }) {
  if (items.length === 0) return <p className="muted">{empty ?? t("目前沒有新聞，請稍後或按「立即更新」。")}</p>;
  return (
    <ul className="news">
      {items.map((n) => {
        const s = sentimentLabel(n.sentiment);
        return (
          <li key={n.id}>
            <a href={n.url} target="_blank" rel="noopener noreferrer">{n.title}</a>
            <div className="news-meta">
              <span className={`tag ${s.cls}`}>{s.text}</span>
              {n.tag && <span className="tag">{newsTagLabel(n.tag)}</span>}
              <span>{n.source}</span>
              <span>{timeAgo(n.published_at)}</span>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
