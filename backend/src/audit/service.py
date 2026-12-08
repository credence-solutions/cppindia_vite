import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.models import AuditLog


async def record_audit(
    db: AsyncSession,
    *,
    action: str,
    staff_user_id: uuid.UUID | None,
    target_type: str | None = None,
    target_id: str | None = None,
    details: dict | None = None,
    ip: str | None = None,
) -> None:
    """Add an audit row and flush. The caller commits."""
    db.add(
        AuditLog(
            action=action,
            staff_user_id=staff_user_id,
            target_type=target_type,
            target_id=target_id,
            details=details,
            ip=ip,
        )
    )
    await db.flush()
