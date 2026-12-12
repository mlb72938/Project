"""密碼雜湊（bcrypt）與 JWT 存取權杖。"""

import logging
import math
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import DEV_SECRET, get_settings
from app.database import get_db
from app.i18n import tr
from app.models import User

ALGORITHM = "HS256"
MAX_FAILED_LOGINS = 5  # 連續輸錯幾次後鎖定
LOCK_MINUTES = 15
logger = logging.getLogger(__name__)
_bearer = HTTPBearer(auto_error=False)

if get_settings().secret_key == DEV_SECRET:
    logger.warning("SECRET_KEY 仍為開發預設值，正式環境請務必設定！")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def _aware(dt: datetime | None) -> datetime | None:
    """SQLite 讀回的時間沒有時區（PostgreSQL 有），一律當成 UTC"""
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def lock_remaining(user: User, now: datetime | None = None) -> timedelta | None:
    """帳號還鎖定多久；沒有鎖定時回傳 None"""
    until = _aware(user.locked_until)
    now = now or datetime.now(UTC)
    return until - now if until and until > now else None


def locked_error(remaining: timedelta) -> HTTPException:
    minutes = max(1, math.ceil(remaining.total_seconds() / 60))
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        tr("密碼錯誤次數過多，帳號暫時鎖定，請 {minutes} 分鐘後再試", minutes=minutes),
        headers={"Retry-After": str(math.ceil(remaining.total_seconds()))},
    )


def check_password(db: Session, user: User, password: str) -> bool:
    """驗證密碼並記錄連續失敗次數；鎖定中或這次達到上限時拋出 429。"""
    if remaining := lock_remaining(user):
        raise locked_error(remaining)
    if verify_password(password, user.password_hash):
        user.failed_logins, user.locked_until = 0, None
        return True
    user.failed_logins = (user.failed_logins or 0) + 1
    if user.failed_logins >= MAX_FAILED_LOGINS:
        user.failed_logins = 0
        user.locked_until = datetime.now(UTC) + timedelta(minutes=LOCK_MINUTES)
        db.commit()
        logger.warning("帳號 %s 連續輸錯密碼，鎖定 %d 分鐘", user.username, LOCK_MINUTES)
        raise locked_error(timedelta(minutes=LOCK_MINUTES))
    db.commit()
    return False


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED, tr("請先登入"), headers={"WWW-Authenticate": "Bearer"}
    )
    if cred is None:
        raise unauthorized
    payload = decode_token(cred.credentials)
    if not payload:
        raise unauthorized
    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active:
        raise unauthorized
    changed = _aware(user.password_changed_at)
    if changed and int(payload.get("iat", 0)) < int(changed.timestamp()):  # 改密碼前簽發的 token
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            tr("密碼已變更，請重新登入"),
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
