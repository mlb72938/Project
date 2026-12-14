import hmac
import time
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import alerts as alert_svc
from app.config import get_settings
from app.database import get_db
from app.i18n import tr
from app.metrics import DAILY_JOBS, FREQUENT_JOBS
from app.models import Alert, CrawlRun, DataQualityIssue, User
from app.schemas import AlertOut, SystemStatus, VersionOut
from app.security import get_current_user

router = APIRouter(prefix="/api", tags=["ops"])
STARTED = time.time()


@router.get("/version", response_model=VersionOut)
def version():
    """公開端點：前端用來顯示版本並偵測是否有新版本。"""
    s = get_settings()
    return VersionOut(
        version=s.app_version, git_sha=s.git_sha, uptime_seconds=round(time.time() - STARTED)
    )


@router.get("/ops/status", response_model=SystemStatus)
def system_status(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = get_settings()
    t0 = time.perf_counter()
    db.execute(text("SELECT 1"))
    db_ms = (time.perf_counter() - t0) * 1000

    jobs = []
    for job in FREQUENT_JOBS + DAILY_JOBS:
        last = db.scalar(
            select(CrawlRun).where(CrawlRun.job == job).order_by(CrawlRun.id.desc()).limit(1)
        )
        last_ok = db.scalar(
            select(func.max(CrawlRun.finished_at)).where(
                CrawlRun.job == job, CrawlRun.status == "success"
            )
        )
        jobs.append(
            {
                "job": job,
                "last_status": last.status if last else None,
                "last_run": last.started_at if last else None,
                "last_success": last_ok,
                "error": (last.error if last and last.status in ("failed", "partial") else ""),
            }
        )
    firing = db.scalars(
        select(Alert).where(Alert.status == "firing").order_by(Alert.id.desc()).limit(20)
    ).all()
    # 同一個 fingerprint 之後若已 resolved，就不算觸發中
    active = []
    for a in firing:
        resolved = db.scalar(
            select(Alert.id)
            .where(Alert.fingerprint == a.fingerprint, Alert.status == "resolved", Alert.id > a.id)
            .limit(1)
        )
        if resolved is None and all(x.fingerprint != a.fingerprint for x in active):
            active.append(a)
    active = alert_svc.still_firing(active)
    quality = db.scalars(
        select(DataQualityIssue)
        .where(DataQualityIssue.created_at >= datetime.now(UTC) - timedelta(hours=24))
        .order_by(DataQualityIssue.id.desc())
        .limit(30)
    ).all()
    return SystemStatus(
        data_quality=quality,
        version=s.app_version,
        git_sha=s.git_sha,
        uptime_seconds=round(time.time() - STARTED),
        db_latency_ms=round(db_ms, 2),
        market_data_provider=s.market_data_provider,
        crawl_jobs=jobs,
        active_alerts=active,
        notifications=[
            n
            for n, ok in (
                ("discord", bool(s.alert_discord_webhook)),
                ("telegram", bool(s.alert_telegram_token and s.alert_telegram_chat_id)),
            )
            if ok
        ],
        grafana_url=s.grafana_url,
    )


@router.get("/ops/alerts", response_model=list[AlertOut])
def list_alerts(
    days: int = Query(default=7, ge=1, le=90),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    since = datetime.now(UTC) - timedelta(days=days)
    return db.scalars(
        select(Alert).where(Alert.received_at >= since).order_by(Alert.id.desc()).limit(200)
    ).all()


@router.post("/ops/alerts", status_code=status.HTTP_202_ACCEPTED)
def receive_alerts(
    payload: dict,
    background: BackgroundTasks,
    authorization: str = Header(default=""),
    db: Session = Depends(get_db),
):
    """Alertmanager webhook。需帶 `Authorization: Bearer <ALERT_WEBHOOK_TOKEN>`。"""
    token = get_settings().alert_webhook_token
    given = authorization.removeprefix("Bearer ").strip()
    if not token or not hmac.compare_digest(given, token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, tr("告警 webhook 的 token 不正確"))
    saved = alert_svc.store_alerts(db, payload)
    background.add_task(alert_svc.forward, saved)
    return {"received": len(saved)}
