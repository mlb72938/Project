"""錯誤訊息：狀態碼一律附上中文意思，英文例外訊息改寫成中文說明。

- describe(exc)：新發生的例外 → 給使用者看的中文說明（爬蟲紀錄、API 的 502 等）。
- humanize(text)：已存下的英文錯誤文字 → 中文（系統狀態頁顯示舊紀錄時使用）。
- validation_message(errors)：FastAPI / Pydantic 的輸入驗證錯誤 → 「欄位：原因」。
"""

import re
from http import HTTPStatus
from urllib.parse import urlsplit

import httpx
from sqlalchemy import exc as sa_exc

HTTP_STATUS_ZH: dict[int, str] = {
    400: "請求格式錯誤",
    401: "未登入或登入已過期",
    403: "拒絕存取",
    404: "找不到資料",
    405: "不支援這個操作",
    408: "請求逾時",
    409: "資料衝突",
    410: "資料已移除",
    413: "資料太大",
    415: "不支援的資料格式",
    422: "資料格式不正確",
    429: "請求太頻繁",
    500: "伺服器內部錯誤",
    501: "功能尚未支援",
    502: "上游服務回應錯誤",
    503: "服務暫時無法使用",
    504: "上游服務回應逾時",
}

# 框架預設的英文 detail（例如路徑不存在時的 "Not Found"）改用的說明
DEFAULT_DETAIL_ZH: dict[int, str] = {
    404: "找不到這個 API 路徑",
    405: "這個 API 不支援此操作方法",
}

UNEXPECTED = "伺服器發生未預期的錯誤，請稍後再試；若持續發生，請到「系統狀態」查看或通知管理員"


def status_text(code: int) -> str:
    """429 → 「429 請求太頻繁」：狀態碼不單獨出現。"""
    desc = HTTP_STATUS_ZH.get(code)
    if desc is None:
        desc = (
            "用戶端請求錯誤"
            if 400 <= code < 500
            else "伺服器錯誤"
            if code >= 500
            else "非預期的回應"
        )
    return f"{code} {desc}"


def default_detail(code: int) -> str:
    return DEFAULT_DETAIL_ZH.get(code) or HTTP_STATUS_ZH.get(code) or status_text(code)


def is_default_phrase(code: int, detail: object) -> bool:
    try:
        return isinstance(detail, str) and detail == HTTPStatus(code).phrase
    except ValueError:
        return False


_CJK = re.compile(r"[㐀-鿿]")


def _host(url: str) -> str:
    return urlsplit(url).hostname or url


_HTTPX_STATUS = re.compile(
    r"(?:Informational response|Redirect response|Client error|Server error) "
    r"'(\d{3})[^']*' for url '([^']+)'(?:\s*For more information check: \S+)?"
)
_REQUESTS_STATUS = re.compile(r"(\d{3}) (?:Client|Server) Error: [^\n]*? for url: (\S+)")
_DNS = re.compile(
    r"\[Errno -?\d+\] (?:Temporary failure in name resolution|Name or service not known|"
    r"nodename nor servname provided, or not known|No address associated with hostname)"
)
_CURL_DNS = re.compile(
    r"(?:Failed to perform, )?curl: \(6\) Could not resolve host: ([\w.-]+?)\.?"
    r"(?: See \S+ first for more details\.)?(?=\s|$|[;；])"
)
_REFUSED = re.compile(r"\[Errno 111\] Connection refused")
_RESET = re.compile(r"\[Errno 104\] Connection reset by peer")
_TIMED_OUT = re.compile(
    r"(?:Failed to perform, )?(?:curl: \(28\) )?"
    r"(?:The (?:read|write|connect) operation timed out|"
    r"Operation timed out after [^;；]*?(?:received|$)|"
    r"Read timed out\.?|Connection timed out|timed out)",
    re.I,
)
_UNIQUE = re.compile(r"\(psycopg\.errors\.UniqueViolation\).*", re.S)
_OLD_429 = re.compile(r"先前回應 429）")

_DNS_ZH = "DNS 查詢失敗（找不到主機，請確認網路或 DNS 設定）"


def humanize(text: str) -> str:
    """把英文錯誤文字改寫成中文；已是中文的部分不動。"""
    if not text:
        return text
    t = _HTTPX_STATUS.sub(
        lambda m: f"{_host(m.group(2))} 回應 {status_text(int(m.group(1)))}", text
    )
    t = _REQUESTS_STATUS.sub(
        lambda m: f"{_host(m.group(2))} 回應 {status_text(int(m.group(1)))}", t
    )
    t = _CURL_DNS.sub(lambda m: f"DNS 查詢失敗（找不到 {m.group(1)}，請確認網路或 DNS 設定）", t)
    t = _DNS.sub(_DNS_ZH, t)
    t = _REFUSED.sub("連線被拒絕（對方服務未啟動或被防火牆阻擋）", t)
    t = _RESET.sub("連線被對方中斷", t)
    t = _TIMED_OUT.sub("連線逾時", t)
    t = _UNIQUE.sub("資料重複，未寫入（違反唯一限制）", t)
    t = _OLD_429.sub(f"先前回應 {status_text(429)}）", t)
    return t.strip()


def _request_host(exc: httpx.RequestError) -> str:
    try:
        return exc.request.url.host or ""
    except RuntimeError:  # 沒有附上 request 的例外
        return ""


def describe(exc: BaseException) -> str:
    """例外 → 中文說明。本專案自己拋出的例外（訊息已是中文）原樣保留。"""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{exc.request.url.host} 回應 {status_text(exc.response.status_code)}"
    if isinstance(exc, httpx.TimeoutException):
        host = _request_host(exc)
        return f"{host} 連線逾時" if host else "連線逾時"
    if isinstance(exc, httpx.RequestError):
        host = _request_host(exc)
        detail = humanize(str(exc))
        if not _CJK.search(detail):
            detail = f"網路錯誤（{type(exc).__name__}）" + (f"：{detail}" if detail else "")
        return f"無法連線到 {host}：{detail}" if host else f"無法連線：{detail}"
    if type(exc).__name__ == "YFRateLimitError":
        return f"Yahoo Finance 回應 {status_text(429)}，請稍後再試"
    if isinstance(exc, sa_exc.IntegrityError):
        return "資料重複或違反資料庫限制，未寫入"
    if isinstance(exc, sa_exc.OperationalError):
        return "資料庫連線失敗"
    msg = humanize(str(exc))
    if not msg:
        return f"未預期的錯誤（{type(exc).__name__}）"
    if not _CJK.search(msg):
        return f"未預期的錯誤（{type(exc).__name__}）：{msg}"
    return msg


# ---------------------------------------------------------------- 輸入驗證

FIELD_ZH: dict[str, str] = {
    "username": "帳號",
    "password": "密碼",
    "email": "Email",
    "symbol": "代號",
    "symbols": "商品清單",
    "name": "名稱",
    "asset_type": "商品類型",
    "quantity": "數量",
    "avg_cost": "平均成本",
    "note": "備註",
    "period": "期間",
    "max_weight": "單一資產權重上限",
    "risk_profile": "投資屬性",
    "base_currency": "基準幣別",
    "limit": "筆數",
    "offset": "略過筆數",
    "days": "天數",
    "compare": "比較期數",
    "window": "滾動視窗",
    "q": "關鍵字",
    "by": "排序依據",
    "side": "買賣方向",
    "category": "分類",
    "tag": "標籤",
    "method": "操作方法",
    "benchmark": "比較基準",
}

PATTERN_HINT: dict[str, str] = {
    "username": "只能使用英文字母、數字與 _ . -",
}

_LOC_SKIP = {"body", "query", "path", "header", "cookie"}


def _num(v: object) -> object:
    return int(v) if isinstance(v, float) and v.is_integer() else v


def _reason(err: dict, field: str) -> str:
    kind = err.get("type", "")
    ctx = err.get("ctx") or {}
    if kind == "missing":
        return "必填"
    if kind == "string_too_short":
        n = ctx.get("min_length", 1)
        return "不能空白" if n == 1 else f"至少 {n} 個字元"
    if kind == "string_too_long":
        return f"最多 {ctx.get('max_length')} 個字元"
    if kind == "string_pattern_mismatch":
        return PATTERN_HINT.get(field, "格式不正確")
    if kind == "too_short":
        return f"至少 {ctx.get('min_length')} 項"
    if kind == "too_long":
        return f"最多 {ctx.get('max_length')} 項"
    if kind == "greater_than":
        return f"需大於 {_num(ctx.get('gt'))}"
    if kind == "greater_than_equal":
        return f"需大於或等於 {_num(ctx.get('ge'))}"
    if kind == "less_than":
        return f"需小於 {_num(ctx.get('lt'))}"
    if kind == "less_than_equal":
        return f"需小於或等於 {_num(ctx.get('le'))}"
    if kind in ("int_parsing", "int_type", "int_from_float"):
        return "需為整數"
    if kind in ("float_parsing", "float_type", "decimal_parsing", "decimal_type"):
        return "需為數字"
    if kind in ("bool_parsing", "bool_type"):
        return "需為是或否"
    if kind == "string_type":
        return "需為文字"
    if kind == "list_type":
        return "需為清單"
    if kind in ("literal_error", "enum"):
        return f"只能是 {ctx.get('expected', '指定的選項')}"
    if kind == "json_invalid":
        return "JSON 格式錯誤"
    if kind in ("model_type", "model_attributes_type", "dict_type"):
        return "資料格式不正確"
    if kind in ("value_error", "assertion_error"):
        msg = (
            str(err.get("msg", "")).removeprefix("Value error, ").removeprefix("Assertion failed, ")
        )
        return msg if _CJK.search(msg) else f"格式不正確（{msg}）"
    return f"格式不正確（{err.get('msg', kind)}）"


def validation_message(errors: list[dict]) -> str:
    """[{loc, type, msg, ctx}] → 「密碼：至少 8 個字元；數量：需大於 0」。"""
    parts: list[str] = []
    for err in errors:
        names = [str(x) for x in err.get("loc", ()) if str(x) not in _LOC_SKIP]
        key = next((x for x in reversed(names) if not x.isdigit()), "")
        label = FIELD_ZH.get(key, key)
        reason = _reason(err, key)
        parts.append(f"{label}：{reason}" if label else reason)
    return "；".join(dict.fromkeys(parts)) or "輸入的資料格式不正確"
