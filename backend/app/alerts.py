"""接收 Alertmanager webhook，存入資料庫並（選用）轉發到 Discord / Telegram。"""

import logging
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.i18n import tk
from app.models import Alert

logger = logging.getLogger(__name__)

# deploy/prometheus/alerts.yml 的 summary / description
# （{{ $labels.x }} → {x}、{{ $value }} → {value}）。告警以中文存檔，
# 顯示時由 i18n.localize 依這些樣板翻譯；tests/test_i18n.py 檢查兩邊一致。
ALERT_TEXTS = [
    tk("後端 API 無回應"),
    tk(
        "Prometheus 已 1 分鐘無法抓取 backend:8000/metrics。"
        "請檢查 docker compose ps / logs backend。"
    ),
    tk("監控目標 {job} 無法連線"),
    tk("{instance} 已 3 分鐘沒有回應。"),
    tk("資料庫無法連線"),
    tk("後端或 postgres-exporter 回報 PostgreSQL 無法連線。"),
    tk("API 5xx 錯誤率過高"),
    tk("近 5 分鐘 5xx 比例 {value}（門檻 5%）。"),
    tk("API 回應變慢"),
    tk("p95 延遲 {value}（門檻 2 秒，已排除最佳化等重運算端點）。"),
    tk("爬蟲 {crawl_job} 超過 3 小時沒有成功"),
    tk("距上次成功 {value}。檢查 make crawler-logs 與網路連線。"),
    tk("爬蟲 {crawl_job} 近 24 小時失敗 {value} 次"),
    tk("來源網站可能變更格式或封鎖請求。"),
    tk("{dataset} 資料驗證失敗 {value} 次（近 24 小時）"),
    tk("爬到的資料未通過驗證，已保留舊資料。到「系統狀態」頁查看原因，常見是來源網站改版。"),
    tk("資料庫超過 26 小時沒有成功備份"),
    tk("最新的每日備份已經 {value}。檢查 docker compose logs backup 與磁碟空間。"),
    tk("找不到資料庫備份指標"),
    tk("backup 服務可能沒有啟動，或備份目錄沒有掛載到 node-exporter（backups/metrics）。"),
    tk("GitHub 上的備份超過 30 小時沒有更新"),
    tk("GitHub 上最新的備份已經 {value}。檢查 docker compose logs backup-github。"),
    tk("VM CPU 使用率過高"),
    tk("CPU 使用率 {value}%，已持續 10 分鐘。"),
    tk("VM 可用記憶體不足 10%"),
    tk("可用比例 {value}。"),
    tk("VM 根目錄磁碟剩餘不到 10%"),
    tk("剩餘 {value}。可執行 docker system prune 清除舊映像。"),
]


def _dt(value: str | None) -> datetime | None:
    if not value or value.startswith("0001-01-01"):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def store_alerts(db: Session, payload: dict) -> list[Alert]:
    saved = []
    for a in payload.get("alerts", []):
        labels = a.get("labels", {})
        ann = a.get("annotations", {})
        alert = Alert(
            fingerprint=(a.get("fingerprint") or "")[:64],
            name=labels.get("alertname", "unknown")[:100],
            severity=labels.get("severity", "warning")[:20],
            status=a.get("status", payload.get("status", "firing"))[:20],
            summary=ann.get("summary", "")[:500],
            description=ann.get("description", ""),
            labels=labels,
            starts_at=_dt(a.get("startsAt")),
            ends_at=_dt(a.get("endsAt")),
        )
        db.add(alert)
        saved.append(alert)
    db.commit()
    return saved


def still_firing(alerts: list[Alert]) -> list[Alert]:
    """資料庫裡觸發中的告警，留下 Alertmanager 也還在觸發的。

    「已恢復」的通知可能送不到：部署時後端重啟、Alertmanager 同時重新載入設定，之後也不會補送。
    只看資料庫的話，這筆告警會一直顯示。連不上 Alertmanager 時照資料庫顯示，不隱藏告警。
    """
    url = get_settings().alertmanager_url.rstrip("/")
    if not url or not alerts:
        return alerts
    try:
        resp = httpx.get(f"{url}/api/v2/alerts", timeout=2)
        resp.raise_for_status()
        live = {a["fingerprint"] for a in resp.json()}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        logger.warning("無法向 Alertmanager 確認告警，依資料庫紀錄顯示：%s", type(exc).__name__)
        return alerts
    return [a for a in alerts if a.fingerprint in live]


def format_message(alerts: list[Alert]) -> str:
    lines = []
    for a in alerts:
        icon = (
            "✅ 已恢復" if a.status == "resolved" else ("🔴" if a.severity == "critical" else "🟠")
        )
        lines.append(f"{icon} [{a.severity}] {a.name}：{a.summary}")
    return "FinAnalyzer 告警\n" + "\n".join(lines)


def forward(alerts: list[Alert]) -> list[str]:
    """轉發到已設定的通知管道，回傳成功送出的管道名稱。"""
    if not alerts:
        return []
    s = get_settings()
    text = format_message(alerts)
    sent = []
    targets = []
    if s.alert_discord_webhook:
        targets.append(("discord", s.alert_discord_webhook, {"content": text[:1900]}))
    if s.alert_telegram_token and s.alert_telegram_chat_id:
        targets.append(
            (
                "telegram",
                f"https://api.telegram.org/bot{s.alert_telegram_token}/sendMessage",
                {"chat_id": s.alert_telegram_chat_id, "text": text[:4000]},
            )
        )
    for name, url, body in targets:
        try:
            httpx.post(url, json=body, timeout=10).raise_for_status()
            sent.append(name)
        except Exception as exc:
            logger.warning("告警轉發到 %s 失敗：%s", name, exc)
    return sent
