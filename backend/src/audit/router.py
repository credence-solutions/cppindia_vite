import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.models import AuditLog
from src.auth.dependencies import CurrentStaff, require_permission
from src.auth.models import StaffUser
from src.common.errors import APIError
from src.database import get_db

router = APIRouter(prefix="/api/v1/admin", tags=["admin-audit"])


def _parse_cursor(raw: str) -> tuple[datetime, uuid.UUID]:
    try:
        ts, _, ident = raw.partition("_")
        parsed = datetime.fromisoformat(ts)
        if parsed.tzinfo is None:
            raise ValueError("naive")
        return parsed, uuid.UUID(ident)
    except ValueError:
        raise APIError(422, "VALIDATION_ERROR", "Invalid request", {"before": "Invalid cursor."})


@router.get("/audit")
async def list_audit(
    action: str | None = None,
    before: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    _: CurrentStaff = Depends(require_permission("audit.view")),
    db: AsyncSession = Depends(get_db),
):
    cursor = _parse_cursor(before) if before else None
    stmt = (
        select(AuditLog, StaffUser.name)
        .outerjoin(StaffUser, StaffUser.id == AuditLog.staff_user_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit + 1)
    )
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if cursor:
        stmt = stmt.where(tuple_(AuditLog.created_at, AuditLog.id) < tuple_(*cursor))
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
    return {"items": items, "next_before": f"{items[-1]['created_at']}_{items[-1]['id']}" if more else None}
