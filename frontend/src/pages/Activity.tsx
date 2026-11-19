import { useEffect, useState } from "react";
import { api, type AuditEntry } from "../api";

const METHODS = ["", "GET", "POST", "PATCH", "DELETE"];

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
        <span className="muted">系統會記錄你在平台上的每一筆輸入（密碼等敏感欄位已遮蔽）</span>
        <div className="spacer" />
        <select value={method} onChange={(e) => setMethod(e.target.value)}>
          {METHODS.map((m) => <option key={m} value={m}>{m || "全部方法"}</option>)}
        </select>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>時間</th><th>方法</th><th>路徑</th><th>輸入內容</th><th className="r">狀態</th><th className="r">耗時</th><th>IP</th></tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={7} className="muted">尚無紀錄</td></tr>}
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{new Date(r.created_at).toLocaleString()}</td>
                <td><span className={`method m-${r.method.toLowerCase()}`}>{r.method}</span></td>
                <td>{r.path}</td>
                <td className="mono">
                  {r.query && <div>?{decodeURIComponent(r.query)}</div>}
                  {r.body != null && <div>{JSON.stringify(r.body)}</div>}
                </td>
                <td className={`r ${r.status_code >= 400 ? "up" : ""}`}>{r.status_code}</td>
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
