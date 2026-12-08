import uuid

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.service import record_audit
from src.auth.dependencies import CurrentStaff, get_current_staff, require_permission
from src.auth.permissions import has_permission
from src.common.errors import APIError
from src.common.request import client_ip
from src.database import get_db
from src.email.models import ChangedVia, EmailLog, EmailPreference, EmailStatus, SuppressedReason
from src.email.resend import get_resender
from src.email.sender import EmailSender, get_email_sender
from src.email.service import set_preference

router = APIRouter(prefix="/api/v1/admin", tags=["admin-email"])

_LOG_PERMISSIONS = {"proposal": "proposal.view", "registration": "registration.view"}


def _log_payload(row: EmailLog) -> dict:
    return {
        "id": str(row.id),
        "template": row.template,
        "status": row.status.value,
        "error": row.error,
        "created_at": row.created_at.isoformat(),
    }


async def require_log_permission(
    related_type: str = Query(...), staff: CurrentStaff = Depends(get_current_staff)
) -> CurrentStaff:
    perm = _LOG_PERMISSIONS.get(related_type)
    if perm is None:
        raise APIError(422, "VALIDATION_ERROR", "Invalid request", {"related_type": "Unsupported related_type."})
    if not has_permission(staff.role, perm):
        raise APIError(403, "FORBIDDEN", "You do not have permission to do this.")
    return staff


require_log_permission.__permission__ = "proposal.view|registration.view"  # type: ignore[attr-defined]


async def require_resend_permission(staff: CurrentStaff = Depends(get_current_staff)) -> CurrentStaff:
    # The concrete permission depends on the log row's resender; the handler checks it.
    return staff


require_resend_permission.__permission__ = "resender-defined"  # type: ignore[attr-defined]


@router.get("/email-stats")
async def email_stats(
    _: CurrentStaff = Depends(require_permission("audit.view")), db: AsyncSession = Depends(get_db)
):
    async def count(*conds) -> int:
        return await db.scalar(select(func.count()).select_from(EmailPreference).where(*conds)) or 0

    return {
        "subscribed": await count(EmailPreference.announcements_opt_in.is_(True), EmailPreference.suppressed.is_(False)),
        "unsubscribed": await count(
            EmailPreference.announcements_opt_in.is_(False), EmailPreference.suppressed.is_(False)
        ),
        "suppressed": await count(EmailPreference.suppressed.is_(True)),
    }


class SuppressIn(BaseModel):
    email: EmailStr


@router.post("/email-preferences/suppress")
async def suppress(
    body: SuppressIn,
    request: Request,
    staff: CurrentStaff = Depends(require_permission("announcement.send")),
    db: AsyncSession = Depends(get_db),
):
    pref = await set_preference(
        db, body.email, via=ChangedVia.admin, suppressed=True, reason=SuppressedReason.manual
    )
    await record_audit(
        db, action="email.suppress", staff_user_id=staff.id, target_type="email_preference",
        target_id=str(pref.id), details={"email": pref.email}, ip=client_ip(request),
    )
    await db.commit()
    return {"email": pref.email, "suppressed": True}


@router.get("/email-log")
async def email_log(
    related_id: str,
    related_type: str = Query(...),
    _: CurrentStaff = Depends(require_log_permission),
    db: AsyncSession = Depends(get_db),
):
    rows = await db.execute(
        select(EmailLog)
        .where(EmailLog.related_type == related_type, EmailLog.related_id == related_id)
        .order_by(EmailLog.created_at.desc(), EmailLog.id)
    )
    return [_log_payload(r) for r in rows.scalars()]


@router.post("/email-log/{log_id}/resend")
async def resend(
    log_id: uuid.UUID,
    request: Request,
    staff: CurrentStaff = Depends(require_resend_permission),
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    row = await db.get(EmailLog, log_id)
    if row is None:
        raise APIError(404, "NOT_FOUND", "Email log entry not found.")
    resender = get_resender(row.template)
    if resender is None:
        raise APIError(409, "NOT_RESENDABLE", "This email cannot be resent.")
    if not has_permission(staff.role, resender.permission):
        raise APIError(403, "FORBIDDEN", "You do not have permission to do this.")
    if row.status != EmailStatus.failed or row.related_id is None:
        raise APIError(409, "NOT_RESENDABLE", "Only failed emails can be resent.")
    await record_audit(
        db, action="email.resend", staff_user_id=staff.id, target_type="email_log",
        target_id=str(row.id), details={"template": row.template}, ip=client_ip(request),
    )
    await db.commit()
    result = await resender.fn(db, sender, row.related_id)
    return _log_payload(result)
