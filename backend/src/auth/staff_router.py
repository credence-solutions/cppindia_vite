import uuid
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.service import record_audit
from src.auth.dependencies import CurrentStaff, require_permission
from src.auth.models import StaffUser
from src.auth.permissions import Role
from src.auth.router import invite_staff, issue_invite, send_invite_email
from src.auth.sessions import revoke_all_sessions
from src.common.errors import APIError
from src.common.request import client_ip
from src.common.text import single_address
from src.database import get_db
from src.email.sender import EmailSender, get_email_sender

router = APIRouter(prefix="/api/v1/admin/staff", tags=["admin-staff"])


def _payload(u: StaffUser) -> dict:
    return {
        "id": str(u.id),
        "email": u.email,
        "name": u.name,
        "role": u.role.value,
        "is_active": u.is_active,
        "totp_enabled": u.totp_enabled,
        # Invited (or 2FA reset) and no password set yet.
        "invite_pending": u.password_hash is None,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
    }


class InviteIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    role: Role

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, v: object) -> object:
        # Exactly one plain address: no lists, display names or CR/LF.
        if not isinstance(v, str) or single_address(v) is None:
            raise ValueError("Enter a valid email address.")
        return single_address(v)


class PatchIn(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


async def _get_user(db: AsyncSession, user_id: uuid.UUID) -> StaffUser:
    user = await db.get(StaffUser, user_id)
    if user is None:
        raise APIError(404, "NOT_FOUND", "Staff user not found.")
    return user


async def apply_staff_change(
    db: AsyncSession, target: StaffUser, *, role: Role | None, is_active: bool | None
) -> list[tuple[str, dict]]:
    """Apply a role/active change, refusing to leave zero active admins.

    Returns the audit (action, details) pairs. Flushes; the caller commits.
    """
    new_role = role if role is not None else target.role
    new_active = is_active if is_active is not None else target.is_active
    was_active_admin = target.is_active and target.role == Role.admin
    stays_active_admin = new_active and new_role == Role.admin
    if was_active_admin and not stays_active_admin:
        # Lock the active admin rows so concurrent demotions serialise.
        rows = await db.execute(
            select(StaffUser.id)
            .where(StaffUser.role == Role.admin, StaffUser.is_active.is_(True))
            .order_by(StaffUser.id)
            .with_for_update()
        )
        if len([r for r in rows.scalars() if r != target.id]) == 0:
            raise APIError(409, "LAST_ADMIN", "At least one active admin is required.")
    events: list[tuple[str, dict]] = []
    if new_role != target.role:
        events.append(("staff.role_change", {"from": target.role.value, "to": new_role.value}))
        target.role = new_role
    if new_active != target.is_active:
        events.append(("staff.reactivate" if new_active else "staff.deactivate", {}))
        target.is_active = new_active
        if not new_active:
            await revoke_all_sessions(db, target.id)
    await db.flush()
    return events


@router.get("")
async def list_staff(
    _: CurrentStaff = Depends(require_permission("staff.manage")), db: AsyncSession = Depends(get_db)
):
    rows = await db.execute(select(StaffUser).order_by(StaffUser.created_at, StaffUser.email))
    return [_payload(u) for u in rows.scalars()]


@router.post("", status_code=201)
async def create_staff(
    body: InviteIn,
    request: Request,
    staff: CurrentStaff = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    await invite_staff(
        db, sender, email=body.email, name=body.name, role=body.role, invited_by=staff.id,
        audit_action="staff.invite", ip=client_ip(request),
    )
    user = await db.scalar(select(StaffUser).where(StaffUser.email == body.email))
    return _payload(user) if user else {}


@router.patch("/{user_id}")
async def update_staff(
    user_id: uuid.UUID,
    body: PatchIn,
    request: Request,
    staff: CurrentStaff = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    if body.role is None and body.is_active is None:
        raise APIError(422, "VALIDATION_ERROR", "Nothing to change.", {"_": "Provide role or is_active."})
    target = await _get_user(db, user_id)
    if target.id == staff.id and (
        (body.role is not None and body.role != target.role) or body.is_active is False
    ):
        raise APIError(409, "CANNOT_MODIFY_SELF", "You cannot change your own role or deactivate yourself.")
    events = await apply_staff_change(db, target, role=body.role, is_active=body.is_active)
    for action, details in events:
        await record_audit(
            db, action=action, staff_user_id=staff.id, target_type="staff_user",
            target_id=str(target.id), details=details, ip=client_ip(request),
        )
    await db.commit()
    return _payload(target)


@router.post("/{user_id}/reset-2fa")
async def reset_2fa(
    user_id: uuid.UUID,
    request: Request,
    staff: CurrentStaff = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    target = await _get_user(db, user_id)
    if target.id == staff.id:
        raise APIError(409, "CANNOT_MODIFY_SELF", "You cannot reset your own 2FA.")
    target.totp_secret = None
    target.totp_enabled = False
    target.last_totp_step = None
    target.password_hash = None
    target.failed_logins = 0
    target.locked_until = None
    await revoke_all_sessions(db, target.id)
    url = await issue_invite(db, target)  # also invalidates older invite tokens
    await record_audit(
        db, action="staff.reset_2fa", staff_user_id=staff.id, target_type="staff_user",
        target_id=str(target.id), ip=client_ip(request),
    )
    await db.commit()
    await send_invite_email(db, sender, target, url)
    return _payload(target)
