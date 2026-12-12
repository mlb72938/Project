"""錯誤訊息：狀態碼一律附上說明，英文例外訊息改寫成看得懂的說明（依請求語言，見 app/i18n.py）。

- describe(exc)：新發生的例外 → 給使用者看的說明（爬蟲紀錄、API 的 502 等）。
- humanize(text)：已存下的英文錯誤文字 → 說明（系統狀態頁顯示舊紀錄時使用）。
- validation_message(errors)：FastAPI / Pydantic 的輸入驗證錯誤 → 「欄位：原因」。
"""

import re
from http import HTTPStatus
from urllib.parse import urlsplit

import httpx
from sqlalchemy import exc as sa_exc

from app.i18n import DEFAULT, localize, tk, tr, tr_for, use_lang

HTTP_STATUS_ZH: dict[int, str] = {
    400: tk("請求格式錯誤"),
    401: tk("未登入或登入已過期"),
    403: tk("拒絕存取"),
    404: tk("找不到資料"),
    405: tk("不支援這個操作"),
    408: tk("請求逾時"),
    409: tk("資料衝突"),
    410: tk("資料已移除"),
    413: tk("資料太大"),
    415: tk("不支援的資料格式"),
    422: tk("資料格式不正確"),
    429: tk("請求太頻繁"),
    500: tk("伺服器內部錯誤"),
    501: tk("功能尚未支援"),
    502: tk("上游服務回應錯誤"),
    503: tk("服務暫時無法使用"),
    504: tk("上游服務回應逾時"),
}

# 框架預設的英文 detail（例如路徑不存在時的 "Not Found"）改用的說明
DEFAULT_DETAIL_ZH: dict[int, str] = {
    404: tk("找不到這個 API 路徑"),
    405: tk("這個 API 不支援此操作方法"),
}

UNEXPECTED = tk("伺服器發生未預期的錯誤，請稍後再試；若持續發生，請到「系統狀態」查看或通知管理員")


def unexpected(lang: str) -> str:
    return tr_for(lang, UNEXPECTED)


def status_text(code: int) -> str:
    """429 → 「429 請求太頻繁」：狀態碼不單獨出現。"""
    desc = HTTP_STATUS_ZH.get(code)
    if desc is None:
        desc = (
            tk("用戶端請求錯誤")
            if 400 <= code < 500
            else tk("伺服器錯誤")
            if code >= 500
            else tk("非預期的回應")
        )
    return tr("{code} {desc}", code=code, desc=tr(desc))


def default_detail(code: int) -> str:
    desc = DEFAULT_DETAIL_ZH.get(code) or HTTP_STATUS_ZH.get(code)
    return tr(desc) if desc else status_text(code)


def is_default_phrase(code: int, detail: object) -> bool:
    try:
        return isinstance(detail, str) and detail == HTTPStatus(code).phrase
    except ValueError:
        return False


# 中文或日文（已是給人看的說明，不是程式的英文例外）
_CJK = re.compile(r"[぀-ヿ㐀-鿿]")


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


def _responded(host: str, code: int) -> str:
    return tr("{host} 回應 {status}", host=host, status=status_text(code))


def humanize(text: str) -> str:
    """把英文錯誤文字改寫成說明；已是中文的部分不動。"""
    if not text:
        return text
    t = _HTTPX_STATUS.sub(lambda m: _responded(_host(m.group(2)), int(m.group(1))), text)
    t = _REQUESTS_STATUS.sub(lambda m: _responded(_host(m.group(2)), int(m.group(1))), t)
    t = _CURL_DNS.sub(
        lambda m: tr("DNS 查詢失敗（找不到 {host}，請確認網路或 DNS 設定）", host=m.group(1)), t
    )
    t = _DNS.sub(lambda _: tr("DNS 查詢失敗（找不到主機，請確認網路或 DNS 設定）"), t)
    t = _REFUSED.sub(lambda _: tr("連線被拒絕（對方服務未啟動或被防火牆阻擋）"), t)
    t = _RESET.sub(lambda _: tr("連線被對方中斷"), t)
    t = _TIMED_OUT.sub(lambda _: tr("連線逾時"), t)
    t = _UNIQUE.sub(lambda _: tr("資料重複，未寫入（違反唯一限制）"), t)
    t = _OLD_429.sub(lambda _: f"先前回應 {status_text(429)}）", t)
    return t.strip()


def stored_message(text: str | None) -> str:
    """資料庫裡的錯誤訊息 → 目前語言：舊的英文例外先改寫成中文，再依樣板翻譯（i18n.localize）"""
    if not text:
        return ""
    with use_lang(DEFAULT):
        zh = humanize(text)
    return localize(zh)


def _request_host(exc: httpx.RequestError) -> str:
    try:
        return exc.request.url.host or ""
    except RuntimeError:  # 沒有附上 request 的例外
        return ""


def describe(exc: BaseException) -> str:
    """例外 → 中文說明。本專案自己拋出的例外（訊息已是中文）原樣保留。"""
    name = type(exc).__name__
    if isinstance(exc, httpx.HTTPStatusError):
        return _responded(exc.request.url.host, exc.response.status_code)
    if isinstance(exc, httpx.TimeoutException):
        host = _request_host(exc)
        return tr("{host} 連線逾時", host=host) if host else tr("連線逾時")
    if isinstance(exc, httpx.RequestError):
        host = _request_host(exc)
        detail = humanize(str(exc))
        if detail == str(exc).strip():  # 沒有可改寫的部分：附上例外類型
            detail = (
                tr("網路錯誤（{type}）：{detail}", type=name, detail=detail)
                if detail
                else tr("網路錯誤（{type}）", type=name)
            )
        return (
            tr("無法連線到 {host}：{detail}", host=host, detail=detail)
            if host
            else tr("無法連線：{detail}", detail=detail)
        )
    if name == "YFRateLimitError":
        return tr("Yahoo Finance 回應 {status}，請稍後再試", status=status_text(429))
    if isinstance(exc, sa_exc.IntegrityError):
        return tr("資料重複或違反資料庫限制，未寫入")
    if isinstance(exc, sa_exc.OperationalError):
        return tr("資料庫連線失敗")
    raw = str(exc).strip()
    msg = humanize(raw)
    if not msg:
        return tr("未預期的錯誤（{type}）", type=name)
    if msg == raw and not _CJK.search(msg):  # 程式的英文例外
        return tr("未預期的錯誤（{type}）：{msg}", type=name, msg=msg)
    return msg


# ---------------------------------------------------------------- 輸入驗證

FIELD_ZH: dict[str, str] = {
    "username": tk("帳號"),
    "password": tk("密碼"),
    "current_password": tk("目前的密碼"),
    "new_password": tk("新密碼"),
    "email": "Email",
    "symbol": tk("代號"),
    "symbols": tk("商品清單"),
    "name": tk("名稱"),
    "asset_type": tk("商品類型"),
    "quantity": tk("數量"),
    "avg_cost": tk("平均成本"),
    "note": tk("備註"),
    "period": tk("期間"),
    "max_weight": tk("單一資產權重上限"),
    "risk_profile": tk("投資屬性"),
    "base_currency": tk("基準幣別"),
    "limit": tk("筆數"),
    "offset": tk("略過筆數"),
    "days": tk("天數"),
    "compare": tk("比較期數"),
    "window": tk("滾動視窗"),
    "q": tk("關鍵字"),
    "by": tk("排序依據"),
    "side": tk("買賣方向"),
    "category": tk("分類"),
    "tag": tk("標籤"),
    "method": tk("操作方法"),
    "benchmark": tk("比較基準"),
}

PATTERN_HINT: dict[str, str] = {
    "username": tk("只能使用英文字母、數字與 _ . -"),
}

_LOC_SKIP = {"body", "query", "path", "header", "cookie"}


def _num(v: object) -> object:
    return int(v) if isinstance(v, float) and v.is_integer() else v


def _reason(err: dict, field: str) -> str:
    kind = err.get("type", "")
    ctx = err.get("ctx") or {}
    if kind == "missing":
        return tr("必填")
    if kind == "string_too_short":
        n = ctx.get("min_length", 1)
        return tr("不能空白") if n == 1 else tr("至少 {n} 個字元", n=n)
    if kind == "string_too_long":
        return tr("最多 {n} 個字元", n=ctx.get("max_length"))
    if kind == "string_pattern_mismatch":
        return tr(PATTERN_HINT.get(field, tk("格式不正確")))
    if kind == "too_short":
        return tr("至少 {n} 項", n=ctx.get("min_length"))
    if kind == "too_long":
        return tr("最多 {n} 項", n=ctx.get("max_length"))
    if kind == "greater_than":
        return tr("需大於 {n}", n=_num(ctx.get("gt")))
    if kind == "greater_than_equal":
        return tr("需大於或等於 {n}", n=_num(ctx.get("ge")))
    if kind == "less_than":
        return tr("需小於 {n}", n=_num(ctx.get("lt")))
    if kind == "less_than_equal":
        return tr("需小於或等於 {n}", n=_num(ctx.get("le")))
    if kind in ("int_parsing", "int_type", "int_from_float"):
        return tr("需為整數")
    if kind in ("float_parsing", "float_type", "decimal_parsing", "decimal_type"):
        return tr("需為數字")
    if kind in ("bool_parsing", "bool_type"):
        return tr("需為是或否")
    if kind == "string_type":
        return tr("需為文字")
    if kind == "list_type":
        return tr("需為清單")
    if kind in ("literal_error", "enum"):
        return tr("只能是 {options}", options=ctx.get("expected") or tr("指定的選項"))
    if kind == "json_invalid":
        return tr("JSON 格式錯誤")
    if kind in ("model_type", "model_attributes_type", "dict_type"):
        return tr("資料格式不正確")
    if kind in ("value_error", "assertion_error"):
        msg = (
            str(err.get("msg", "")).removeprefix("Value error, ").removeprefix("Assertion failed, ")
        )
        return msg if _CJK.search(msg) else tr("格式不正確（{msg}）", msg=msg)
    return tr("格式不正確（{msg}）", msg=err.get("msg", kind))


def validation_message(errors: list[dict]) -> str:
    """[{loc, type, msg, ctx}] → 「密碼：至少 8 個字元；數量：需大於 0」。"""
    parts: list[str] = []
    for err in errors:
        names = [str(x) for x in err.get("loc", ()) if str(x) not in _LOC_SKIP]
        key = next((x for x in reversed(names) if not x.isdigit()), "")
        label = tr(FIELD_ZH[key]) if key in FIELD_ZH else key
        reason = _reason(err, key)
        parts.append(tr("{label}：{reason}", label=label, reason=reason) if label else reason)
    return tr("；").join(dict.fromkeys(parts)) or tr("輸入的資料格式不正確")
