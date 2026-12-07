from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, User
from app.schemas import AuditLogOut
from app.security import get_current_user

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("/me", response_model=list[AuditLogOut])
def my_activity(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, description="略過最新的幾筆，用於分頁"),
    method: str | None = Query(default=None, description="只看特定方法，如 POST"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog).where(AuditLog.user_id == user.id)
    if method:
        stmt = stmt.where(AuditLog.method == method.upper())
    return db.scalars(stmt.order_by(AuditLog.id.desc()).offset(offset).limit(limit)).all()
