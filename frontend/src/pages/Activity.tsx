import { useEffect, useState } from "react";
import { api, type AuditEntry } from "../api";
import { statusMessage, statusShort } from "../errors";
import { fmtDateTime, t, tk, translated } from "../i18n";

const METHODS = ["", "GET", "POST", "PATCH", "DELETE"];
const METHOD_LABEL: Record<string, string> = translated({ GET: tk("查詢"), POST: tk("新增／送出"), PATCH: tk("修改"), DELETE: tk("刪除") });
const PAGE = 20;
const PREVIEW = 60;
const WHEN: Intl.DateTimeFormatOptions = { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false };

function decode(q: string) {
  try {
    return decodeURIComponent(q);
  } catch {
    return q;
  }
}

/** 輸入內容（查詢參數與送出的資料）：太長時先顯示開頭，點一下展開 */
function Payload({ r }: { r: AuditEntry }) {
  const text = [r.query ? `?${decode(r.query)}` : "", r.body != null ? JSON.stringify(r.body) : ""].filter(Boolean).join(" ");
  if (!text) return <span className="muted">—</span>;
  if (text.length <= PREVIEW) return <span className="wrap-all">{text}</span>;
  return (
    <details className="payload">
      <summary>{text.slice(0, PREVIEW)}…</summary>
      <div className="wrap-all">{text}</div>
    </details>
  );
}

export default function Activity() {
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [method, setMethod] = useState("");
  const [page, setPage] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let stale = false; // 篩選或頁數又改變後，忽略較晚回來的舊結果
    setError("");
    // 多拿一筆來判斷是否還有下一頁
    api.myActivity({ method: method || undefined, limit: PAGE + 1, offset: page * PAGE })
      .then((r) => {
        if (stale) return;
        setHasNext(r.length > PAGE);
        setRows(r.slice(0, PAGE));
      })
      .catch((e) => !stale && setError(e.message));
    return () => { stale = true; };
  }, [method, page]);

  const pager = (
    <div className="pager">
      <button className="ghost" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>{t("← 較新")}</button>
      <span className="muted small-text">{t("第 {page} 頁 · 每頁 {size} 筆", { page: page + 1, size: PAGE })}</span>
      <button className="ghost" disabled={!hasNext} onClick={() => setPage((p) => p + 1)}>{t("較舊 →")}</button>
    </div>
  );

  return (
    <section>
      <div className="title-row">
        <h1>{t("活動紀錄")}</h1>
        <span className="muted">{t("你在平台上的每一次操作都會記錄下來，密碼等敏感欄位已遮蔽。")}</span>
        <div className="spacer" />
        <select value={method} onChange={(e) => { setMethod(e.target.value); setPage(0); }} aria-label={t("操作類型")}>
          {METHODS.map((m) => <option key={m} value={m}>{m ? t("{label}（{method}）", { label: METHOD_LABEL[m], method: m }) : t("全部操作")}</option>)}
        </select>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="table-wrap">
        <table className="activity-table">
          <thead>
            <tr><th>{t("時間")}</th><th>{t("操作")}</th><th>{t("路徑")}</th><th>{t("輸入內容")}</th><th className="r">{t("結果")}</th><th className="r hide-sm">{t("耗時")}</th><th className="hide-sm">IP</th></tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={7} className="muted">{page === 0 ? t("還沒有紀錄。") : t("沒有更舊的紀錄了。")}</td></tr>}
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="when" title={fmtDateTime(r.created_at)}>{fmtDateTime(r.created_at, WHEN)}</td>
                <td><span className={`method m-${r.method.toLowerCase()}`} title={r.method}>{METHOD_LABEL[r.method] ?? r.method}</span></td>
                <td className="mono small-text wrap-all path">{r.path}</td>
                <td className="mono small-text input"><Payload r={r} /></td>
                <td className={`r ${r.status_code >= 400 ? "up" : ""}`} title={r.status_code < 400 ? `HTTP ${r.status_code}` : statusMessage(r.status_code)}>
                  {statusShort(r.status_code)}
                  <small className="muted"> {r.status_code}</small>
                </td>
                <td className="r hide-sm">{r.duration_ms.toFixed(0)} ms</td>
                <td className="hide-sm">{r.ip}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(page > 0 || hasNext) && pager}
    </section>
  );
}
