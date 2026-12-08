from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.models import AuditLog
from src.auth.dependencies import CurrentStaff, require_permission
from src.auth.models import StaffUser
from src.database import get_db

router = APIRouter(prefix="/api/v1/admin", tags=["admin-audit"])


@router.get("/audit")
async def list_audit(
    action: str | None = None,
    before: datetime | None = None,
    limit: int = Query(50, ge=1, le=200),
    _: CurrentStaff = Depends(require_permission("audit.view")),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(AuditLog, StaffUser.name)
        .outerjoin(StaffUser, StaffUser.id == AuditLog.staff_user_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit + 1)
    )
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if before:
        stmt = stmt.where(AuditLog.created_at < before)
    rows = (await db.execute(stmt)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    items = [
        {
            "id": str(a.id),
            "created_at": a.created_at.isoformat(),
            "action": a.action,
            "staff_user_id": str(a.staff_user_id) if a.staff_user_id else None,
            "staff_name": name,
            "target_type": a.target_type,
            "target_id": a.target_id,
            "details": a.details,
            "ip": a.ip,
        }
        for a, name in rows
    ]
    return {"items": items, "next_before": items[-1]["created_at"] if more else None}
