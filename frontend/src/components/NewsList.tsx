import type { News } from "../api";

export function sentimentLabel(s: number) {
  if (s > 0.1) return { text: "偏多", cls: "up" };
  if (s < -0.1) return { text: "偏空", cls: "down" };
  return { text: "中性", cls: "muted" };
}

function timeAgo(iso: string | null) {
  if (!iso) return "";
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 60) return `${Math.max(mins, 0)} 分鐘前`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)} 小時前`;
  return `${Math.round(mins / 1440)} 天前`;
}

export default function NewsList({ items, empty = "目前沒有新聞，請稍後或按「立即更新」。" }: { items: News[]; empty?: string }) {
  if (items.length === 0) return <p className="muted">{empty}</p>;
  return (
    <ul className="news">
      {items.map((n) => {
        const s = sentimentLabel(n.sentiment);
        return (
          <li key={n.id}>
            <a href={n.url} target="_blank" rel="noopener noreferrer">{n.title}</a>
            <div className="news-meta">
              <span className={`tag ${s.cls}`}>{s.text}</span>
              {n.tag && <span className="tag">{n.tag}</span>}
              <span>{n.source}</span>
              <span>{timeAgo(n.published_at)}</span>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
