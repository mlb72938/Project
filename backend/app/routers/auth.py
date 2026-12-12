from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.i18n import tr
from app.models import User
from app.schemas import LoginIn, PasswordChangeIn, RegisterIn, TokenOut, UserOut, UserUpdate
from app.security import (
    check_password,
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _token(user: User) -> TokenOut:
    return TokenOut(access_token=create_access_token(user), user=UserOut.model_validate(user))


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.username == payload.username)):
        raise HTTPException(status.HTTP_409_CONFLICT, tr("此帳號已被註冊"))
    user = User(
        username=payload.username,
        email=payload.email,
        password_hash=hash_password(payload.password),
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    db.commit()
    return _token(user)


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, tr("帳號或密碼錯誤"))
    if not check_password(db, user, payload.password):  # 連續輸錯會鎖定（429）
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, tr("帳號或密碼錯誤"))
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, tr("帳號已停用"))
    user.last_login_at = datetime.now(UTC)
    db.commit()
    return _token(user)


@router.post("/password", response_model=TokenOut)
def change_password(
    payload: PasswordChangeIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """變更密碼：之前簽發的 token 全部失效，回傳新的 token 讓目前的裝置維持登入。"""
    if not check_password(db, user, payload.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, tr("目前的密碼不正確"))
    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, tr("新密碼不能與目前的密碼相同"))
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = datetime.now(UTC).replace(microsecond=0)
    db.commit()
    return _token(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: UserUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """更新個人設定（Email、風險屬性）。"""
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(user, k, v)
    db.commit()
    return user
