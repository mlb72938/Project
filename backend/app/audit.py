"""ASGI 中介層：把每一筆 /api 請求的輸入資訊寫入 audit_logs。

- 會記錄：使用者、方法、路徑、查詢參數、JSON 內容、狀態碼、IP、User-Agent、耗時
- 名稱含 password / token / secret 的欄位一律遮蔽成 "***"
"""

import json
import logging
import time

from anyio import to_thread
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.database import SessionLocal
from app.models import AuditLog
from app.security import decode_token

logger = logging.getLogger(__name__)

SKIP_PATHS = {"/api/health"}
SENSITIVE = ("password", "token", "secret")
MAX_BODY = 10_000


def redact(value):
    if isinstance(value, dict):
        return {
            k: "***" if any(s in k.lower() for s in SENSITIVE) else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def _parse_body(raw: bytes):
    if not raw:
        return None
    if len(raw) > MAX_BODY:
        return f"<{len(raw)} bytes omitted>"
    try:
        return redact(json.loads(raw))
    except (ValueError, UnicodeDecodeError):
        return "<non-JSON body omitted>"


def _write(entry: dict) -> None:
    try:
        with SessionLocal() as db:
            db.add(AuditLog(**entry))
            db.commit()
    except Exception:  # 稽核失敗不能影響主要請求
        logger.exception("寫入 audit log 失敗")


class AuditMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api") or path in SKIP_PATHS:
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        chunks: list[bytes] = []
        status_holder = {"code": 500}

        async def recv() -> Message:
            msg = await receive()
            if msg["type"] == "http.request":
                chunks.append(msg.get("body", b""))
            return msg

        async def snd(msg: Message) -> None:
            if msg["type"] == "http.response.start":
                status_holder["code"] = msg["status"]
            await send(msg)

        try:
            await self.app(scope, recv, snd)
        finally:
            headers = {k.decode().lower(): v.decode(errors="ignore") for k, v in scope["headers"]}
            user_id, username = None, ""
            auth = headers.get("authorization", "")
            if auth.lower().startswith("bearer "):
                payload = decode_token(auth[7:])
                if payload:
                    user_id, username = int(payload["sub"]), payload.get("username", "")
            body = _parse_body(b"".join(chunks))
            if not username and isinstance(body, dict) and isinstance(body.get("username"), str):
                username = body["username"][:50]  # 登入 / 註冊時從輸入取得帳號
            client = scope.get("client") or ("", 0)
            entry = {
                "user_id": user_id,
                "username": username,
                "method": scope["method"],
                "path": path[:300],
                "query": scope.get("query_string", b"").decode(errors="ignore")[:1000],
                "body": body,
                "status_code": status_holder["code"],
                "ip": headers.get("x-real-ip") or client[0] or "",
                "user_agent": headers.get("user-agent", "")[:300],
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
            }
            await to_thread.run_sync(_write, entry)
