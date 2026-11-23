"""接收 Alertmanager webhook，存入資料庫並（選用）轉發到 Discord / Telegram。"""

import logging
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Alert

logger = logging.getLogger(__name__)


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
