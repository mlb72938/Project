"""Prometheus 指標：HTTP 請求（中介層）＋ 從資料庫即時計算的業務指標（collector）。

/metrics 不在 /api 底下，nginx 只代理 /api，因此不會對外公開，只有 Prometheus 在內部網路抓取。
"""

import time
from datetime import UTC, datetime, timedelta

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from prometheus_client.core import REGISTRY, GaugeMetricFamily
from prometheus_client.registry import Collector
from sqlalchemy import func, select
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings

REQUESTS = Counter("finapp_http_requests_total", "HTTP 請求數", ["method", "route", "status"])
LATENCY = Histogram(
    "finapp_http_request_duration_seconds",
    "HTTP 請求耗時",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
IN_PROGRESS = Gauge("finapp_http_requests_in_progress", "處理中的請求數")
BUILD_INFO = Gauge("finapp_build_info", "版本資訊", ["version", "git_sha"])

# 每 30 分鐘執行的爬蟲工作（適用 CrawlerStale 告警）與收盤後才更新的台股工作
FREQUENT_JOBS = ("market_overview", "watched_prices", "market_news", "industry_news")
DAILY_JOBS = (
    "tw_securities",
    "tw_etf_info",
    "tw_industry_index",
    "etf_holdings",
    "tw_chips",
    "tw_dividends",
    "rating_calibration",
)


def _route_template(app, scope: Scope) -> str:
    """用路由樣板（/api/assets/{symbol}）當標籤，避免每個代號都產生一條時間序列。"""
    for route in app.router.routes:
        match, _ = route.matches(scope)
        if match == Match.FULL:
            return getattr(route, "path", scope["path"])
    return "unmatched"


class MetricsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/metrics":
            await self.app(scope, receive, send)
            return
        status = {"code": 500}

        async def snd(msg: Message) -> None:
            if msg["type"] == "http.response.start":
                status["code"] = msg["status"]
            await send(msg)

        start = time.perf_counter()
        IN_PROGRESS.inc()
        try:
            await self.app(scope, receive, snd)
        finally:
            IN_PROGRESS.dec()
            route = _route_template(scope["app"], scope) if "app" in scope else scope["path"]
            REQUESTS.labels(scope["method"], route, str(status["code"])).inc()
            LATENCY.labels(scope["method"], route).observe(time.perf_counter() - start)


class BusinessCollector(Collector):
    """每次被抓取時從 DB 計算：爬蟲距上次成功的秒數、近 24h 失敗數、使用者數、告警數…"""

    def collect(self):
        from app.database import SessionLocal
        from app.models import Alert, CrawlRun, DataQualityIssue, NewsArticle, User

        now = datetime.now(UTC)
        age = GaugeMetricFamily(
            "finapp_crawl_last_success_age_seconds",
            "各爬蟲工作距上次成功的秒數",
            # 不用 job：Prometheus 會把它改名成 exported_job，告警與圖例會顯示抓取工作名稱 backend
            labels=["crawl_job"],
        )
        failed = GaugeMetricFamily(
            "finapp_crawl_failures_24h", "近 24 小時各爬蟲工作失敗次數", labels=["crawl_job"]
        )
        users = GaugeMetricFamily("finapp_users_total", "註冊使用者數")
        news = GaugeMetricFamily("finapp_news_articles_total", "新聞筆數")
        alerts = GaugeMetricFamily("finapp_alerts_firing", "目前觸發中的告警數")
        up = GaugeMetricFamily("finapp_db_up", "資料庫可連線")
        quality = GaugeMetricFamily(
            "finapp_data_quality_issues_24h",
            "近 24 小時爬蟲資料驗證問題數（error 已阻擋寫入）",
            labels=["dataset", "severity"],
        )
        try:
            with SessionLocal() as db:
                for job in FREQUENT_JOBS + DAILY_JOBS:
                    n_fail = db.scalar(
                        select(func.count()).where(
                            CrawlRun.job == job,
                            CrawlRun.status == "failed",
                            CrawlRun.started_at >= now - timedelta(hours=24),
                        )
                    )
                    failed.add_metric([job], n_fail or 0)
                    if job not in FREQUENT_JOBS:
                        continue  # 每日更新的工作不適用「3 小時沒有成功」告警
                    last = db.scalar(
                        select(func.max(CrawlRun.finished_at)).where(
                            CrawlRun.job == job, CrawlRun.status == "success"
                        )
                    )
                    if last is not None:
                        last = last if last.tzinfo else last.replace(tzinfo=UTC)
                        age.add_metric([job], (now - last).total_seconds())
                for dataset, severity, n in db.execute(
                    select(DataQualityIssue.dataset, DataQualityIssue.severity, func.count())
                    .where(DataQualityIssue.created_at >= now - timedelta(hours=24))
                    .group_by(DataQualityIssue.dataset, DataQualityIssue.severity)
                ).all():
                    quality.add_metric([dataset, severity], n)
                users.add_metric([], db.scalar(select(func.count()).select_from(User)) or 0)
                news.add_metric([], db.scalar(select(func.count()).select_from(NewsArticle)) or 0)
                alerts.add_metric(
                    [], db.scalar(select(func.count()).where(Alert.status == "firing")) or 0
                )
                up.add_metric([], 1)
        except Exception:  # DB 掛掉時仍要回傳 db_up=0，讓告警觸發
            up.add_metric([], 0)
        yield from (age, failed, users, news, alerts, up, quality)


_registered = False


def setup_metrics() -> None:
    global _registered
    if _registered:
        return
    settings = get_settings()
    BUILD_INFO.labels(settings.app_version, settings.git_sha).set(1)
    REGISTRY.register(BusinessCollector())
    _registered = True


async def metrics_endpoint(_: Request) -> Response:
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
