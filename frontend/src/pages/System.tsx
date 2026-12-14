import { useEffect, useState } from "react";
import { api, type AlertItem, type SystemStatus } from "../api";
import Icon from "../components/Icon";
import { SkeletonCards, Tabs, useTabParam } from "../components/motion";
import { jobLabel } from "../labels";
import { APP_SHA, APP_VERSION } from "../version";
import { fmtDateTime, t, tk, translated } from "../i18n";

const DATASET_LABEL: Record<string, string> = translated({
  tw_etf_info: tk("ETF 官方資料"),
  etf_holdings: tk("ETF 持股張數"),
  rating: tk("綜合評價"),
  tw_chips: tk("三大法人與融資融券"),
  live: tk("來源契約測試"),
});
const RUN_STATUS: Record<string, [string, string]> = {
  success: [tk("成功"), "good"],
  partial: [tk("部分完成"), "warn"],
  failed: [tk("失敗"), "bad"],
  running: [tk("執行中"), "idle"],
};
const SEVERITY_LABEL: Record<string, string> = translated({ critical: tk("嚴重"), warning: tk("警告"), info: tk("資訊") });
// 資料驗證規則（backend/app/crawler/validate.py）
const RULE_LABEL: Record<string, string> = translated({
  empty: tk("持股是空的"),
  duplicate_code: tk("代號重複"),
  negative_shares: tk("股數為負"),
  count_drop: tk("持股家數驟減"),
  coverage_high: tk("持股市值高於規模"),
  coverage_low: tk("持股市值遠低於規模"),
  coverage_partial: tk("持股只占部分規模"),
  stale: tk("資料過舊"),
  fetch_failed: tk("抓取失敗"),
  units_invalid: tk("單位數不合理"),
  units_change_not_lot: tk("申贖不是整張"),
  units_change_mismatch: tk("申贖與單位數差額不符"),
  premium_extreme: tk("折溢價過大"),
  name_missing: tk("沒有名稱"),
  name_not_clean: tk("名稱未清理"),
  name_too_long: tk("名稱過長"),
  rows_low: tk("資料筆數過少"),
  score_range: tk("分數超出範圍"),
  factor_range: tk("面向分數超出範圍"),
  weights_sum: tk("權重合計不為 1"),
});

type View = "jobs" | "quality" | "alerts";
const VIEW_KEYS: View[] = ["jobs", "quality", "alerts"];

function ago(iso: string | null) {
  if (!iso) return "—";
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (m < 60) return t("{n} 分鐘前", { n: Math.max(m, 0) });
  if (m < 1440) return t("{n} 小時前", { n: Math.round(m / 60) });
  return t("{n} 天前", { n: Math.round(m / 1440) });
}

function uptime(s: number) {
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  return d ? t("{d} 天 {h} 小時", { d, h }) : h ? t("{h} 小時 {m} 分", { h, m }) : t("{m} 分鐘", { m });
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
        <h1>{t("系統狀態")}</h1>
        <span className={`status-pill ${firing ? "bad" : "good"}`}>
          <Icon name={firing ? "alert" : "check"} size={14} /> {firing ? t("{n} 項告警觸發中", { n: firing }) : t("所有服務正常")}
        </span>
        <div className="spacer" />
        {st?.grafana_url && (
          <a className="btn-link" href={st.grafana_url} target="_blank" rel="noopener noreferrer">
            {t("開啟 Grafana 監控")} <Icon name="external" size={14} />
          </a>
        )}
        <button className="icon-btn" onClick={load} title={t("重新整理")} aria-label={t("重新整理")}><Icon name="refresh" /></button>
      </div>
      {error && <p className="error">{error}</p>}
      {!st ? <SkeletonCards count={5} /> : (
        <>
          <div className="cards stagger">
            <div className="card"><div className="card-label">{t("後端版本")}</div><div className="card-value small mono">{st.version}</div><small className="muted">{st.git_sha}</small></div>
            <div className="card"><div className="card-label">{t("前端版本")}</div><div className="card-value small mono">{APP_VERSION}</div><small className={mismatch ? "up" : "muted"}>{mismatch ? t("與後端不同，請重新整理") : APP_SHA}</small></div>
            <div className="card"><div className="card-label">{t("已運行")}</div><div className="card-value small">{uptime(st.uptime_seconds)}</div></div>
            <div className="card"><div className="card-label">{t("資料庫延遲")}</div><div className="card-value small">{st.db_latency_ms.toFixed(1)} ms</div></div>
            <div className="card"><div className="card-label">{t("行情來源")}</div><div className="card-value small">{st.market_data_provider === "demo" ? t("模擬資料") : st.market_data_provider === "yfinance" ? "Yahoo Finance" : st.market_data_provider}</div></div>
            <div className="card"><div className="card-label">{t("告警通知管道")}</div><div className="card-value small">{st.notifications.length ? st.notifications.join(t("、")) : t("僅站內")}</div></div>
          </div>

          {firing > 0 && (
            <>
              <h2>{t("觸發中的告警")}</h2>
              <div className="alert-list stagger">
                {st.active_alerts.map((a) => (
                  <div key={a.id} className={`alert-card ${a.severity}`}>
                    <Icon name="alert" />
                    <div>
                      <b>{a.summary || a.name}</b>
                      <div className="muted small-text">{a.description}</div>
                      <div className="muted small-text">{a.name} · {SEVERITY_LABEL[a.severity] ?? a.severity} · {t("{ago}開始", { ago: ago(a.starts_at) })}</div>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}

          <Tabs
            tabs={[
              ["jobs", tk("爬蟲工作")],
              ["quality", st.data_quality.length ? t("資料驗證（{n}）", { n: st.data_quality.length }) : t("資料驗證")],
              ["alerts", alerts.length ? t("告警紀錄（{n}）", { n: alerts.length }) : t("告警紀錄")],
            ]}
            value={view}
            onChange={setView}
          />
          <div className="tab-panel" key={view}>
            {view === "jobs" && (
              <>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>{t("工作")}</th><th>{t("最近狀態")}</th><th>{t("最近執行")}</th><th>{t("最近成功")}</th><th>{t("錯誤")}</th></tr></thead>
                    <tbody className="stagger-rows">
                      {st.crawl_jobs.map((j) => (
                        <tr key={j.job}>
                          <td>{jobLabel(j.job)}</td>
                          <td>
                            <span className={`status-pill ${RUN_STATUS[j.last_status ?? ""]?.[1] ?? "idle"}`}>
                              {t(RUN_STATUS[j.last_status ?? ""]?.[0] ?? "") || t("尚未執行")}
                            </span>
                          </td>
                          <td>{ago(j.last_run)}</td>
                          <td>{ago(j.last_success)}</td>
                          <td className="muted small-text wrap-text">{j.error || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
            {view === "quality" && (
              <>
                <p className="muted small-text">{t("近 24 小時爬到的資料中，未通過驗證規則的項目（最多 30 筆）。「錯誤」的資料不會寫入資料庫。")}</p>
                {st.data_quality.length === 0 ? (
                  <p className="muted">{t("近 24 小時爬到的資料都通過驗證。")}</p>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>{t("時間")}</th><th>{t("資料")}</th><th>{t("對象")}</th><th>{t("規則")}</th><th>{t("嚴重度")}</th><th>{t("說明")}</th></tr></thead>
                      <tbody>
                        {st.data_quality.map((q, i) => (
                          <tr key={i}>
                            <td>{fmtDateTime(q.created_at)}</td>
                            <td>{DATASET_LABEL[q.dataset] ?? q.dataset}</td>
                            <td className="mono">{q.subject}</td>
                            <td title={q.rule}>{RULE_LABEL[q.rule] ?? q.rule}</td>
                            <td><span className={`sev ${q.severity === "error" ? "critical" : "warning"}`}>{q.severity === "error" ? t("錯誤（未寫入）") : t("警告")}</span></td>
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
                <p className="muted small-text">{t("近 7 天收到的告警（含已恢復）。")}</p>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>{t("時間")}</th><th>{t("告警")}</th><th>{t("嚴重度")}</th><th>{t("狀態")}</th><th>{t("規則")}</th></tr></thead>
                    <tbody>
                      {alerts.length === 0 && <tr><td colSpan={5} className="muted">{t("近 7 天沒有告警。")}</td></tr>}
                      {alerts.map((a) => (
                        <tr key={a.id}>
                          <td>{fmtDateTime(a.received_at)}</td>
                          <td>{a.summary || a.name}</td>
                          <td><span className={`sev ${a.severity}`}>{SEVERITY_LABEL[a.severity] ?? a.severity}</span></td>
                          <td>{a.status === "firing" ? t("觸發中") : t("已恢復")}</td>
                          <td className="muted small-text mono">{a.name}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="muted small-text">
                  {t("告警由 Prometheus 依規則判斷（服務無回應、錯誤率或延遲過高、爬蟲停擺、資料驗證失敗、備份過期、主機資源不足等），經 Alertmanager 送到本系統；在 .env 設定 Discord 或 Telegram 後也會同步推播。")}
                </p>
              </>
            )}
          </div>
        </>
      )}
    </section>
  );
}
