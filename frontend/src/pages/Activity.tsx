import { useEffect, useState } from "react";
import { api, type AuditEntry } from "../api";

const METHODS = ["", "GET", "POST", "PATCH", "DELETE"];
const METHOD_LABEL: Record<string, string> = { GET: "查詢", POST: "新增／送出", PATCH: "修改", DELETE: "刪除" };

export default function Activity() {
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [method, setMethod] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.myActivity(method || undefined).then(setRows).catch((e) => setError(e.message));
  }, [method]);

  return (
    <section>
      <div className="title-row">
        <h1>活動紀錄</h1>
        <span className="muted">你在平台上的每一次操作都會記錄下來，密碼等敏感欄位已遮蔽。</span>
        <div className="spacer" />
        <select value={method} onChange={(e) => setMethod(e.target.value)} aria-label="操作類型">
          {METHODS.map((m) => <option key={m} value={m}>{m ? `${METHOD_LABEL[m]}（${m}）` : "全部操作"}</option>)}
        </select>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>時間</th><th>操作</th><th>路徑</th><th>輸入內容</th><th className="r">結果</th><th className="r">耗時</th><th>IP</th></tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={7} className="muted">還沒有紀錄。</td></tr>}
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{new Date(r.created_at).toLocaleString()}</td>
                <td><span className={`method m-${r.method.toLowerCase()}`} title={r.method}>{METHOD_LABEL[r.method] ?? r.method}</span></td>
                <td className="mono small-text wrap-all">{r.path}</td>
                <td className="mono small-text wrap-all">
                  {r.query && <div>?{decodeURIComponent(r.query)}</div>}
                  {r.body != null && <div>{JSON.stringify(r.body)}</div>}
                </td>
                <td className={`r ${r.status_code >= 400 ? "up" : ""}`} title={`HTTP ${r.status_code}`}>
                  {r.status_code < 400 ? "成功" : r.status_code === 401 || r.status_code === 403 ? "未授權" : "失敗"}
                  <small className="muted"> {r.status_code}</small>
                </td>
                <td className="r">{r.duration_ms.toFixed(0)} ms</td>
                <td>{r.ip}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
