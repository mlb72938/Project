"""後端產生的文字依請求語言回傳。

前端每個請求都帶 Accept-Language（zh-TW / en / ja），LanguageMiddleware 把它存進 contextvar，
tr("中文原文 {變數}", 變數=...) 依目前語言查 app/locales/<lang>.json；查不到就用中文原文。
爬蟲等背景工作沒有請求，維持繁體中文；存進資料庫的中文訊息（爬蟲紀錄、資料驗證）在讀取時用
localize() 依樣板還原成目前語言。tests/test_i18n.py 檢查每個 tr() 的鍵都有英文、日文翻譯。
"""

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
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


@contextmanager
def use_lang(lang: str):
    """暫時切換語言，例如把例外說明先產生成中文再存檔"""
    token = _current.set(lang)
    try:
        yield
    finally:
        _current.reset(token)


# ---------------------------------------------------------------- 已存檔的中文訊息

# 樣板變數的比對範圍：預設任意文字；狀態碼、主機名稱、數字收窄，避免誤配
_SLOT = {
    "code": r"\d{3}",
    "host": r"[\w.-]+",
    "n": r"[-+\d.,]+",
    "days": r"[-+\d.,]+",
    "minutes": r"[-+\d.,]+",
}
_SEP = {"zh-TW": "；", "en": "; ", "ja": "；"}
_COLON = {"zh-TW": "：", "en": ": ", "ja": "："}
_SPLIT_SEP = re.compile(r"；|; ")
_SPLIT_COLON = re.compile(r"：|: ")


@cache
def _templates() -> list[tuple[re.Pattern, str]]:
    """有 {變數} 的鍵 → (正規式, 鍵)；固定文字越多的樣板越先比對"""
    out = []
    for key in _DICTS["en"]:
        if "{" not in key:
            continue
        parts = re.split(r"\{(\w+)\}", key)
        if len(parts) < 3 or not any(parts[0::2]):
            continue
        seen: set[str] = set()
        rx = ""
        for i, part in enumerate(parts):
            if i % 2 == 0:
                rx += re.escape(part)
            elif part in seen:
                rx += f"(?P={part})"
            else:
                seen.add(part)
                rx += f"(?P<{part}>{_SLOT.get(part, '.+?')})"
        out.append((re.compile(rf"^{rx}$", re.S), key))
    out.sort(key=lambda x: -len(re.sub(r"\{\w+\}", "", x[1])))
    return out


def _localize_one(lang: str, text: str, depth: int) -> str:
    s = text.strip()
    if not s:
        return text
    if s in _DICTS[lang]:
        return _DICTS[lang][s]
    if depth > 3:
        return text
    for rx, key in _templates():
        m = rx.match(s)
        if m:
            kw = {k: _localize_one(lang, v, depth + 1) for k, v in m.groupdict().items()}
            return tr_for(lang, key, **kw)
    parts = _SPLIT_COLON.split(s, maxsplit=1)
    if len(parts) == 2:  # 「來源：原因」：兩邊分別翻譯
        head, rest = (_localize_one(lang, p, depth + 1) for p in parts)
        return head + _COLON[lang] + rest
    return text


def localize(text: str | None) -> str:
    """資料庫裡的中文訊息（背景工作以中文產生）→ 目前語言；比對不到的部分原樣保留。"""
    lang = _current.get()
    if not text or lang not in _DICTS:
        return text or ""
    return _SEP[lang].join(_localize_one(lang, seg, 0) for seg in _SPLIT_SEP.split(text))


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
