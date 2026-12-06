"""爬蟲共用的 HTTP 工具：可辨識的 User-Agent、逾時，以及對同一主機的最小請求間隔。

TWSE、TPEx 與各投信網站都是公開資料，但不應密集請求：同一主機兩次請求之間至少間隔
MIN_INTERVAL 秒。被拒絕（403）時直接回報錯誤，不改用瀏覽器 User-Agent 規避。
"""

import threading
import time
from urllib.parse import urlsplit

import httpx

from app.config import get_settings

MIN_INTERVAL = 1.0  # 秒
_last: dict[str, float] = {}
_lock = threading.Lock()


def _wait(url: str, interval: float) -> None:
    host = urlsplit(url).hostname or ""
    with _lock:
        now = time.monotonic()
        wait = _last.get(host, 0) + interval - now
        _last[host] = max(now, _last.get(host, 0) + interval)
    if wait > 0:
        time.sleep(wait)


def client() -> httpx.Client:
    """帶 cookie 的 client（部分投信網站第一次請求會先轉址設定 cookie）"""
    s = get_settings()
    return httpx.Client(
        headers={"User-Agent": s.crawler_user_agent},
        timeout=s.crawl_timeout_seconds * 2,
        follow_redirects=True,
    )


def request(
    c: httpx.Client, method: str, url: str, interval: float = MIN_INTERVAL, **kw
) -> httpx.Response:
    _wait(url, interval)
    resp = c.request(method, url, **kw)
    resp.raise_for_status()
    return resp


def get_json(url: str, interval: float = MIN_INTERVAL, **kw):
    with client() as c:
        return request(c, "GET", url, interval, headers={"Accept": "application/json"}, **kw).json()
