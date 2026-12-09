"""後端產生的文字依請求語言回傳。

前端每個請求都帶 Accept-Language（zh-TW / en / ja），LanguageMiddleware 把它存進 contextvar，
tr("中文原文 {變數}", 變數=...) 依目前語言查 app/locales/<lang>.json；查不到就用中文原文。
爬蟲等背景工作沒有請求，維持繁體中文。tests/test_i18n.py 檢查每個 tr() 的鍵都有英文、日文翻譯。
"""

import json
from contextvars import ContextVar
from pathlib import Path

LANGS = ("zh-TW", "en", "ja")
DEFAULT = "zh-TW"
_LOCALES = Path(__file__).parent / "locales"
_DICTS: dict[str, dict[str, str]] = {
    lang: json.loads((_LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
    for lang in ("en", "ja")
}
_current: ContextVar[str] = ContextVar("lang", default=DEFAULT)


def pick(accept_language: str | None) -> str:
    """Accept-Language → zh-TW / en / ja（依出現順序取第一個支援的語言）"""
    for part in (accept_language or "").split(","):
        tag = part.split(";")[0].strip().lower()
        if tag.startswith("zh"):
            return "zh-TW"
        if tag.startswith("ja"):
            return "ja"
        if tag.startswith("en"):
            return "en"
    return DEFAULT


def get_lang() -> str:
    return _current.get()


class _Keep(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def tr_for(lang: str, text: str, **kw: object) -> str:
    s = _DICTS.get(lang, {}).get(text, text)
    return s.format_map(_Keep(kw)) if kw else s


def tk(text: str) -> str:
    """標記常數中要翻譯的文字（使用時再 tr()），讓 tests/test_i18n.py 找得到"""
    return text


def tr(text: str, **kw: object) -> str:
    """依目前請求的語言翻譯：tr("找不到商品 {symbol}", symbol="AAPL")"""
    return tr_for(_current.get(), text, **kw)


class LanguageMiddleware:
    """純 ASGI middleware：在整個請求期間設定語言（同步端點在 threadpool 執行時也拿得到）"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        header = dict(scope.get("headers") or []).get(b"accept-language", b"").decode("latin-1")
        token = _current.set(pick(header))
        try:
            await self.app(scope, receive, send)
        finally:
            _current.reset(token)
