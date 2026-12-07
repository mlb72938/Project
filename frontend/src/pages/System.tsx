import { useEffect, useState } from "react";
import { api, type AlertItem, type SystemStatus } from "../api";
import Icon from "../components/Icon";
import { SkeletonCards } from "../components/motion";
import { APP_SHA, APP_VERSION } from "../version";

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
const DATASET_LABEL: Record<string, string> = {
  tw_etf_info: "ETF 官方資料",
  etf_holdings: "ETF 持股張數",
  rating: "綜合評價",
  tw_chips: "三大法人與融資融券",
};

function ago(iso: string | null) {
  if (!iso) return "—";
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (m < 60) return `${Math.max(m, 0)} 分鐘前`;
  if (m < 1440) return `${Math.round(m / 60)} 小時前`;
  return `${Math.round(m / 1440)} 天前`;
}

function uptime(s: number) {
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  return d ? `${d} 天 ${h} 小時` : h ? `${h} 小時 ${m} 分` : `${m} 分鐘`;
}

export default function System() {
  const [st, setSt] = useState<SystemStatus | null>(null);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [error, setError] = useState("");

  const load = () => {
    api.systemStatus().then(setSt).catch((e) => setError(e.message));
    api.alerts(7).then(setAlerts).catch(() => {});
  };
  useEffect(() => {
    load();
    const id = window.setInterval(load, 30000);
    return () => window.clearInterval(id);
  }, []);

  const firing = st?.active_alerts.length ?? 0;
  const mismatch = st && APP_SHA !== "local" && st.git_sha !== APP_SHA;

  return (
    <section>
      <div className="title-row">
        <h1>系統狀態</h1>
        <span className={`status-pill ${firing ? "bad" : "good"}`}>
          <Icon name={firing ? "alert" : "check"} size={14} /> {firing ? `${firing} 項告警觸發中` : "所有服務正常"}
        </span>
        <div className="spacer" />
        {st?.grafana_url && (
          <a className="btn-link" href={st.grafana_url} target="_blank" rel="noopener noreferrer">
            開啟 Grafana 監控 <Icon name="external" size={14} />
          </a>
        )}
        <button className="icon-btn" onClick={load} title="重新整理" aria-label="重新整理"><Icon name="refresh" /></button>
      </div>
      {error && <p className="error">{error}</p>}
      {!st ? <SkeletonCards count={5} /> : (
        <>
          <div className="cards stagger">
            <div className="card"><div className="card-label">後端版本</div><div className="card-value small mono">{st.version}</div><small className="muted">{st.git_sha}</small></div>
            <div className="card"><div className="card-label">前端版本</div><div className="card-value small mono">{APP_VERSION}</div><small className={mismatch ? "up" : "muted"}>{mismatch ? "與後端不同，請重新整理" : APP_SHA}</small></div>
            <div className="card"><div className="card-label">已運行</div><div className="card-value small">{uptime(st.uptime_seconds)}</div></div>
            <div className="card"><div className="card-label">資料庫延遲</div><div className="card-value small">{st.db_latency_ms.toFixed(1)} ms</div></div>
            <div className="card"><div className="card-label">行情來源</div><div className="card-value small">{st.market_data_provider}</div></div>
            <div className="card"><div className="card-label">告警通知管道</div><div className="card-value small">{st.notifications.length ? st.notifications.join("、") : "僅站內"}</div></div>
          </div>

          {firing > 0 && (
            <>
              <h2>觸發中的告警</h2>
              <div className="alert-list stagger">
                {st.active_alerts.map((a) => (
                  <div key={a.id} className={`alert-card ${a.severity}`}>
                    <Icon name="alert" />
                    <div>
                      <b>{a.summary || a.name}</b>
                      <div className="muted small-text">{a.description}</div>
                      <div className="muted small-text">{a.name} · {a.severity} · 開始於 {ago(a.starts_at)}</div>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}

          <h2>爬蟲工作</h2>
          <div className="table-wrap">
            <table>
              <thead><tr><th>工作</th><th>最近狀態</th><th>最近執行</th><th>最近成功</th><th>錯誤</th></tr></thead>
              <tbody className="stagger-rows">
                {st.crawl_jobs.map((j) => (
                  <tr key={j.job}>
                    <td>{JOB_LABEL[j.job] ?? j.job}</td>
                    <td>
                      <span className={`status-pill ${j.last_status === "success" ? "good" : j.last_status === "failed" ? "bad" : "idle"}`}>
                        {j.last_status === "success" ? "成功" : j.last_status === "failed" ? "失敗" : j.last_status ?? "未執行"}
                      </span>
                    </td>
                    <td>{ago(j.last_run)}</td>
                    <td>{ago(j.last_success)}</td>
                    <td className="muted small-text">{j.error || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h2>資料驗證（近 24 小時）</h2>
          {st.data_quality.length === 0 ? (
            <p className="muted">近 24 小時爬到的資料都通過驗證。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>時間</th><th>資料</th><th>對象</th><th>規則</th><th>嚴重度</th><th>說明</th></tr></thead>
                <tbody>
                  {st.data_quality.map((q, i) => (
                    <tr key={i}>
                      <td>{new Date(q.created_at).toLocaleString()}</td>
                      <td>{DATASET_LABEL[q.dataset] ?? q.dataset}</td>
                      <td className="mono">{q.subject}</td>
                      <td className="mono">{q.rule}</td>
                      <td><span className={`sev ${q.severity === "error" ? "critical" : "warning"}`}>{q.severity === "error" ? "錯誤（未寫入）" : "警告"}</span></td>
                      <td className="muted small-text">{q.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h2>近 7 天告警紀錄</h2>
          <div className="table-wrap">
            <table>
              <thead><tr><th>時間</th><th>告警</th><th>嚴重度</th><th>狀態</th><th>說明</th></tr></thead>
              <tbody>
                {alerts.length === 0 && <tr><td colSpan={5} className="muted">近 7 天沒有告警。</td></tr>}
                {alerts.map((a) => (
                  <tr key={a.id}>
                    <td>{new Date(a.received_at).toLocaleString()}</td>
                    <td>{a.name}</td>
                    <td><span className={`sev ${a.severity}`}>{a.severity}</span></td>
                    <td>{a.status === "firing" ? "觸發" : "已恢復"}</td>
                    <td className="muted small-text">{a.summary}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted small-text">
            告警由 Prometheus 規則判斷（後端無回應、5xx 比例過高、延遲過高、爬蟲停擺、主機資源不足等），經 Alertmanager 送到本系統；
            在 .env 設定 Discord 或 Telegram 後也會同步推播。
          </p>
        </>
      )}
    </section>
  );
}
