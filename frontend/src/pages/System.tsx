import { useEffect, useState } from "react";
import { api, type AlertItem, type SystemStatus } from "../api";
import Icon from "../components/Icon";
import { SkeletonCards, Tabs, useTabParam } from "../components/motion";
import { jobLabel } from "../labels";
import { APP_SHA, APP_VERSION } from "../version";

const DATASET_LABEL: Record<string, string> = {
  tw_etf_info: "ETF 官方資料",
  etf_holdings: "ETF 持股張數",
  rating: "綜合評價",
  tw_chips: "三大法人與融資融券",
  live: "來源契約測試",
};
const RUN_STATUS: Record<string, [string, string]> = {
  success: ["成功", "good"],
  failed: ["失敗", "bad"],
  running: ["執行中", "idle"],
};
const SEVERITY_LABEL: Record<string, string> = { critical: "嚴重", warning: "警告", info: "資訊" };
// 資料驗證規則（backend/app/crawler/validate.py）
const RULE_LABEL: Record<string, string> = {
  empty: "持股是空的",
  duplicate_code: "代號重複",
  negative_shares: "股數為負",
  count_drop: "持股家數驟減",
  coverage_high: "持股市值高於規模",
  coverage_low: "持股市值遠低於規模",
  coverage_partial: "持股只占部分規模",
  stale: "資料過舊",
  fetch_failed: "抓取失敗",
  units_invalid: "單位數不合理",
  units_change_not_lot: "申贖不是整張",
  units_change_mismatch: "申贖與單位數差額不符",
  premium_extreme: "折溢價過大",
  name_missing: "沒有名稱",
  name_not_clean: "名稱未清理",
  name_too_long: "名稱過長",
  rows_low: "資料筆數過少",
  score_range: "分數超出範圍",
  factor_range: "面向分數超出範圍",
  weights_sum: "權重合計不為 1",
};

type View = "jobs" | "quality" | "alerts";
const VIEW_KEYS: View[] = ["jobs", "quality", "alerts"];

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
  const [view, setView] = useTabParam(VIEW_KEYS, "jobs");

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
            <div className="card"><div className="card-label">行情來源</div><div className="card-value small">{st.market_data_provider === "demo" ? "模擬資料" : st.market_data_provider === "yfinance" ? "Yahoo Finance" : st.market_data_provider}</div></div>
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
                      <div className="muted small-text">{a.name} · {SEVERITY_LABEL[a.severity] ?? a.severity} · {ago(a.starts_at)}開始</div>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}

          <Tabs
            tabs={[
              ["jobs", "爬蟲工作"],
              ["quality", st.data_quality.length ? `資料驗證（${st.data_quality.length}）` : "資料驗證"],
              ["alerts", alerts.length ? `告警紀錄（${alerts.length}）` : "告警紀錄"],
            ]}
            value={view}
            onChange={setView}
          />
          <div className="tab-panel" key={view}>
            {view === "jobs" && (
              <>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>工作</th><th>最近狀態</th><th>最近執行</th><th>最近成功</th><th>錯誤</th></tr></thead>
                    <tbody className="stagger-rows">
                      {st.crawl_jobs.map((j) => (
                        <tr key={j.job}>
                          <td>{jobLabel(j.job)}</td>
                          <td>
                            <span className={`status-pill ${RUN_STATUS[j.last_status ?? ""]?.[1] ?? "idle"}`}>
                              {RUN_STATUS[j.last_status ?? ""]?.[0] ?? "尚未執行"}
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
              </>
            )}
            {view === "quality" && (
              <>
                <p className="muted small-text">近 24 小時爬到的資料中，未通過驗證規則的項目（最多 30 筆）。「錯誤」的資料不會寫入資料庫。</p>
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
                            <td title={q.rule}>{RULE_LABEL[q.rule] ?? q.rule}</td>
                            <td><span className={`sev ${q.severity === "error" ? "critical" : "warning"}`}>{q.severity === "error" ? "錯誤（未寫入）" : "警告"}</span></td>
                            <td className="muted small-text">{q.message}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
            {view === "alerts" && (
              <>
                <p className="muted small-text">近 7 天收到的告警（含已恢復）。</p>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>時間</th><th>告警</th><th>嚴重度</th><th>狀態</th><th>規則</th></tr></thead>
                    <tbody>
                      {alerts.length === 0 && <tr><td colSpan={5} className="muted">近 7 天沒有告警。</td></tr>}
                      {alerts.map((a) => (
                        <tr key={a.id}>
                          <td>{new Date(a.received_at).toLocaleString()}</td>
                          <td>{a.summary || a.name}</td>
                          <td><span className={`sev ${a.severity}`}>{SEVERITY_LABEL[a.severity] ?? a.severity}</span></td>
                          <td>{a.status === "firing" ? "觸發中" : "已恢復"}</td>
                          <td className="muted small-text mono">{a.name}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="muted small-text">
                  告警由 Prometheus 依規則判斷（服務無回應、錯誤率或延遲過高、爬蟲停擺、資料驗證失敗、備份過期、主機資源不足等），
                  經 Alertmanager 送到本系統；在 .env 設定 Discord 或 Telegram 後也會同步推播。
                </p>
              </>
            )}
          </div>
        </>
      )}
    </section>
  );
}
