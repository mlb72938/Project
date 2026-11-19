"""RSS 新聞來源（Google News、Yahoo Finance）。

使用公開 RSS 而非直接解析 HTML：格式穩定、負擔小，也較符合網站使用規範。
"""

import logging
from datetime import UTC, datetime
from urllib.parse import quote_plus

import feedparser
import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


def google_news_url(query: str, lang: str = "zh-TW") -> str:
    if lang == "en":
        return f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
    return (
        f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    )


def yahoo_finance_url(symbol: str) -> str:
    return (
        "https://feeds.finance.yahoo.com/rss/2.0/headline"
        f"?s={quote_plus(symbol)}&region=US&lang=en-US"
    )


def _published(entry) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime(*parsed[:6], tzinfo=UTC) if parsed else None


def fetch_feed(url: str, limit: int = 30) -> list[dict]:
    """下載並解析 RSS，回傳 [{title, url, source, summary, published_at}]。"""
    settings = get_settings()
    resp = httpx.get(
        url,
        headers={"User-Agent": settings.crawler_user_agent},
        timeout=settings.crawl_timeout_seconds,
        follow_redirects=True,
    )
    resp.raise_for_status()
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
