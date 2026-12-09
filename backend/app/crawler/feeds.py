"""RSS 新聞來源（Google News、Yahoo Finance）。

使用公開 RSS 而非直接解析 HTML：格式穩定、負擔小，也較符合網站使用規範。

請求節流：同一主機至少間隔 NEWS_INTERVAL 秒。回應 429（請求過多）時，該主機暫停
Retry-After 指定的時間（沒有指定時從 10 分鐘起倍增，最長 2 小時），暫停期間直接略過，
不再送出請求；成功一次後重設。
"""

import logging
import threading
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus, urlsplit

import feedparser
import httpx

from app.config import get_settings
from app.crawler import http
from app.errors import status_text
from app.i18n import tr

logger = logging.getLogger(__name__)

NEWS_INTERVAL = 3.0
BACKOFF_START = 600.0
BACKOFF_MAX = 7200.0
_cooldown: dict[str, tuple[float, int]] = {}  # 主機 → (暫停到 monotonic 時間, 連續被限流次數)
_cooldown_lock = threading.Lock()


class RateLimited(Exception):
    """來源網站要求降低請求頻率（429），暫停期間不送出請求"""


def cooldown_remaining(url_or_host: str) -> float:
    host = urlsplit(url_or_host).hostname or url_or_host
    with _cooldown_lock:
        until, _ = _cooldown.get(host, (0.0, 0))
    return max(0.0, until - time.monotonic())


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError):
        return None


def _limited(host: str, retry_after: str | None) -> float:
    with _cooldown_lock:
        _, level = _cooldown.get(host, (0.0, 0))
        wait = _retry_after(retry_after)
        if wait is None:
            wait = min(BACKOFF_MAX, BACKOFF_START * 2**level)
        wait = min(max(wait, 60.0), BACKOFF_MAX)
        _cooldown[host] = (time.monotonic() + wait, level + 1)
    return wait


def _ok(host: str) -> None:
    with _cooldown_lock:
        _cooldown.pop(host, None)


# Google News 的語言 / 地區參數：zh（台灣繁中）、en（美國）、ja（日本）
_GOOGLE_NEWS_REGION = {
    "zh": "hl=zh-TW&gl=TW&ceid=TW:zh-Hant",
    "en": "hl=en-US&gl=US&ceid=US:en",
    "ja": "hl=ja&gl=JP&ceid=JP:ja",
}


def google_news_url(query: str, lang: str = "zh") -> str:
    region = _GOOGLE_NEWS_REGION.get(lang, _GOOGLE_NEWS_REGION["zh"])
    return f"https://news.google.com/rss/search?q={quote_plus(query)}&{region}"


def yahoo_finance_url(symbol: str) -> str:
    return (
        "https://feeds.finance.yahoo.com/rss/2.0/headline"
        f"?s={quote_plus(symbol)}&region=US&lang=en-US"
    )


def _published(entry) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime(*parsed[:6], tzinfo=UTC) if parsed else None


def fetch_feed(url: str, limit: int = 30) -> list[dict]:
    """下載並解析 RSS，回傳 [{title, url, source, summary, published_at}]。

    主機暫停中或回應 429 時拋出 RateLimited。
    """
    settings = get_settings()
    host = urlsplit(url).hostname or ""
    if (left := cooldown_remaining(host)) > 0:
        raise RateLimited(
            tr(
                "{host} 暫停中（先前回應 {status}），約 {minutes} 分鐘後恢復",
                host=host,
                status=status_text(429),
                minutes=f"{left / 60:.0f}",
            )
        )
    http._wait(url, NEWS_INTERVAL)
    resp = httpx.get(
        url,
        headers={"User-Agent": settings.crawler_user_agent},
        timeout=settings.crawl_timeout_seconds,
        follow_redirects=True,
    )
    if resp.status_code == 429:
        wait = _limited(host, resp.headers.get("Retry-After"))
        logger.warning("%s 回應 429，暫停 %.0f 分鐘", host, wait / 60)
        raise RateLimited(
            tr(
                "{host} 回應 {status}，暫停 {minutes} 分鐘",
                host=host,
                status=status_text(429),
                minutes=f"{wait / 60:.0f}",
            )
        )
    resp.raise_for_status()
    _ok(host)
    feed = feedparser.parse(resp.content)
    items = []
    for e in feed.entries[:limit]:
        link = e.get("link")
        title = (e.get("title") or "").strip()
        if not link or not title:
            continue
        source = ""
        if isinstance(e.get("source"), dict):
            source = e["source"].get("title", "")
        source = source or feed.feed.get("title", "")
        # Google News 標題格式為「標題 - 來源」
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        summary = e.get("summary", "")
        if "<" in summary:  # Google News 的 summary 是 HTML 連結清單，不保留
            summary = ""
        items.append(
            {
                "title": title[:500],
                "url": link[:1000],
                "source": source[:200],
                "summary": summary[:2000],
                "published_at": _published(e),
            }
        )
    return items
