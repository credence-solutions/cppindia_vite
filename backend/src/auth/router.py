import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.service import record_audit
from src.auth.dependencies import CurrentStaff, get_current_staff
from src.auth.models import StaffSession, StaffUser
from src.auth.passwords import hash_password, validate_password, verify_password
from src.auth.permissions import PERMISSIONS, Role
from src.auth.sessions import (
    clear_session_cookie,
    create_session,
    list_sessions,
    revoke_all_sessions,
    set_session_cookie,
)
from src.auth.totp import (
    decrypt_secret,
    encrypt_secret,
    new_totp_secret,
    provisioning_uri,
    qr_svg,
    totp_step,
)
from src.common.errors import APIError
from src.common.rate_limit import rate_limit
from src.common.request import client_ip
from src.common.text import normalize_email
from src.common.tokens import sign_value, unsign_value
from src.config import get_config
from src.database import get_db
from src.email.sender import EmailSender, get_email_sender
from src.email.service import send_email
from src.settings import get_settings
from src.tokens.models import TokenPurpose
from src.tokens.service import invalidate_tokens, issue_token, use_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


async def _session_row(db: AsyncSession, staff: CurrentStaff) -> StaffSession:
    sess = await db.get(StaffSession, staff.session_id_hash)
    assert sess is not None
    return sess


def _user_payload(user, role: Role, permissions, csrf_token: str) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "role": role.value,
        "permissions": sorted(permissions),
        "csrf_token": csrf_token,
    }


@router.get("/me")
async def me(staff: CurrentStaff = Depends(get_current_staff), db: AsyncSession = Depends(get_db)):
    sess = await _session_row(db, staff)
    return _user_payload(staff, staff.role, staff.permissions, sess.csrf_token)


@router.post("/logout")
async def logout(
    response: Response, staff: CurrentStaff = Depends(get_current_staff), db: AsyncSession = Depends(get_db)
):
    await revoke_all_sessions(db, staff.id)
    await db.commit()
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/sessions")
async def sessions(staff: CurrentStaff = Depends(get_current_staff), db: AsyncSession = Depends(get_db)):
    rows = await list_sessions(db, staff.id)
    return [
        {
            "public_id": str(s.public_id),
            "ip": s.ip,
            "user_agent": s.user_agent,
            "created_at": s.created_at.isoformat(),
            "expires_at": s.expires_at.isoformat(),
            "current": s.id_hash == staff.session_id_hash,
        }
        for s in rows
    ]


@router.delete("/sessions/{public_id}")
async def revoke_session(
    public_id: uuid.UUID, staff: CurrentStaff = Depends(get_current_staff), db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        update(StaffSession)
        .where(
            StaffSession.public_id == public_id,
            StaffSession.staff_user_id == staff.id,
            StaffSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()
    if result.rowcount == 0:
        raise APIError(404, "NOT_FOUND", "Session not found.")
    return {"ok": True}


# ---------------------------------------------------------------- login

_LOGIN_SALT = "login-totp"
_BAD_CREDENTIALS = ("INVALID_CREDENTIALS", "Email or password is incorrect.")
# Verified against when the email is unknown, so timing does not reveal which emails exist.
_DUMMY_HASH = hash_password("dummy-password-for-timing")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _invalid_link() -> APIError:
    return APIError(400, "TOKEN_INVALID", "This link isn't valid.")


class LoginIn(BaseModel):
    email: str
    password: str


class TotpIn(BaseModel):
    login_token: str
    code: str


async def _fail(
    db: AsyncSession, user: StaffUser | None, reason: str, request: Request, error: APIError, *, count: bool = False
) -> None:
    """Audit (and optionally count) a failed attempt, commit, then raise."""
    if user is not None and count:
        cfg = get_config()
        user.failed_logins += 1
        if user.failed_logins >= cfg.get("auth.max_failed_logins", 5):
            user.locked_until = _now() + timedelta(minutes=cfg.get("auth.lockout_minutes", 15))
            user.failed_logins = 0
    await record_audit(
        db,
        action="login.failed",
        staff_user_id=user.id if user else None,
        target_type="staff_user" if user else None,
        target_id=str(user.id) if user else None,
        details={"reason": reason},
        ip=client_ip(request),
    )
    await db.commit()
    raise error


def _locked(user: StaffUser) -> bool:
    return user.locked_until is not None and user.locked_until > _now()


def totp_required() -> bool:
    """Whether staff must use a TOTP code (config `auth.require_totp`)."""
    return bool(get_config().get("auth.require_totp", True))


def _account_ready(user: StaffUser) -> bool:
    """Finished setting up from the invite: TOTP enrolled, or (2FA off) a password set."""
    if totp_required():
        return bool(user.totp_enabled and user.totp_secret)
    return user.password_hash is not None


def _locked_error() -> APIError:
    return APIError(429, "ACCOUNT_LOCKED", "Too many failed attempts. Try again later.")


@router.post("/login", dependencies=[Depends(rate_limit("login_per_ip"))])
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    email = normalize_email(body.email)
    user = await db.scalar(select(StaffUser).where(StaffUser.email == email))
    bad = APIError(401, *_BAD_CREDENTIALS)
    if user is None:
        verify_password(body.password, _DUMMY_HASH)
        await _fail(db, None, "unknown_email", request, bad)
    assert user is not None
    ok = verify_password(body.password, user.password_hash or _DUMMY_HASH) and user.password_hash is not None
    if _locked(user):
        # Only someone who knows the password learns the account is locked; others
        # see the generic 401 (and do not extend the lock).
        await _fail(db, user, "locked", request, _locked_error() if ok else bad)
    if not ok:
        await _fail(db, user, "bad_password", request, bad, count=True)
    if not user.is_active:
        await _fail(db, user, "inactive", request, bad)
    if not _account_ready(user):
        await _fail(
            db, user, "not_enrolled", request,
            APIError(403, "TOTP_NOT_ENROLLED", "Finish setting up your account from the invite email."),
        )
    if not totp_required():
        return {"step": "done", **await _complete_login(db, user, request, response)}
    expires = int(time.time()) + get_config().get("auth.login_challenge_seconds", 300)
    token = sign_value(str(user.id), secret=get_settings().session_secret, salt=_LOGIN_SALT, expires_at=expires)
    return {"step": "totp", "login_token": token}


async def _claim_totp_step(db: AsyncSession, user: StaffUser, step: int | None) -> bool:
    """Record `step` as used; False if it (or a later step) was already used.

    A conditional UPDATE, so two concurrent requests with the same code cannot both win.
    """
    if step is None:
        return False
    res = await db.execute(
        update(StaffUser)
        .where(
            StaffUser.id == user.id,
            or_(StaffUser.last_totp_step.is_(None), StaffUser.last_totp_step < step),
        )
        .values(last_totp_step=step)
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        return False
    user.last_totp_step = step
    return True


@router.post("/totp", dependencies=[Depends(rate_limit("login_per_ip"))])
async def login_totp(body: TotpIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    raw_id = unsign_value(body.login_token, secret=get_settings().session_secret, salt=_LOGIN_SALT)
    user = None
    if raw_id:
        try:
            user = await db.get(StaffUser, uuid.UUID(raw_id))
        except ValueError:
            user = None
    if user is None:
        raise APIError(401, "LOGIN_EXPIRED", "Your sign-in attempt expired. Please sign in again.")
    bad_code = APIError(401, "INVALID_CODE", "That code is incorrect.")
    if _locked(user):
        await _fail(db, user, "locked", request, _locked_error())
    if not user.is_active:
        await _fail(db, user, "inactive", request, APIError(401, *_BAD_CREDENTIALS))
    if not user.totp_enabled or not user.totp_secret:
        await _fail(
            db, user, "not_enrolled", request,
            APIError(403, "TOTP_NOT_ENROLLED", "Finish setting up your account from the invite email."),
        )
    try:
        step = totp_step(decrypt_secret(user.totp_secret), body.code)
    except InvalidToken:
        logger.error("Cannot decrypt TOTP secret for staff user %s; key rotated or data corrupt", user.id)
        step = None
    valid = await _claim_totp_step(db, user, step)
    if not valid:
        await _fail(db, user, "bad_totp", request, bad_code, count=True)
    return await _complete_login(db, user, request, response)


async def _complete_login(db: AsyncSession, user: StaffUser, request: Request, response: Response) -> dict:
    """Start a session for a fully authenticated user, set the cookie and audit it."""
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = _now()
    raw, csrf = await create_session(
        db, user, ip=client_ip(request), user_agent=request.headers.get("user-agent", "")
    )
    await record_audit(
        db, action="login.success", staff_user_id=user.id, target_type="staff_user",
        target_id=str(user.id), details={}, ip=client_ip(request),
    )
    await db.commit()
    set_session_cookie(response, raw)
    return {"csrf_token": csrf, "user": _user_payload(user, user.role, PERMISSIONS[user.role], csrf)}


# ---------------------------------------------------------------- invite

class InviteStartIn(BaseModel):
    token: str


class InviteAcceptIn(BaseModel):
    token: str
    password: str
    code: str = ""


def _site_url(path: str, raw: str) -> str:
    return f"{get_settings().site_base_url.rstrip('/')}{path}?t={raw}"


async def issue_invite(db: AsyncSession, user: StaffUser) -> str:
    """Invalidate older invite tokens, issue a fresh one and return the accept URL. Caller commits."""
    await invalidate_tokens(db, target_id=user.id, purpose=TokenPurpose.staff_invite)
    hours = get_config().get("tokens.invite_hours", 72)
    raw = await issue_token(
        db,
        purpose=TokenPurpose.staff_invite,
        target_id=user.id,
        email=user.email,
        expires_at=_now() + timedelta(hours=hours),
    )
    return _site_url("/dashboard/accept-invite", raw)


async def send_invite_email(db: AsyncSession, sender: EmailSender, user: StaffUser, url: str) -> None:
    await send_email(
        db, sender, to=user.email, template="staff_invite", context={"link": url, "name": user.name},
        related_type="staff_user", related_id=str(user.id),
    )


async def invite_staff(
    db: AsyncSession,
    sender: EmailSender,
    *,
    email: str,
    name: str,
    role: Role,
    invited_by: uuid.UUID | None,
    audit_action: str = "staff.invite",
    ip: str | None = None,
) -> str:
    email = normalize_email(email)
    if await db.scalar(select(StaffUser.id).where(StaffUser.email == email)):
        raise APIError(409, "STAFF_EXISTS", "A staff user with this email already exists.")
    user = StaffUser(email=email, name=name.strip(), role=role, is_active=True, totp_enabled=False)
    db.add(user)
    await db.flush()
    url = await issue_invite(db, user)
    await record_audit(
        db, action=audit_action, staff_user_id=invited_by, target_type="staff_user",
        target_id=str(user.id), details={"role": role.value}, ip=ip,
    )
    await db.commit()
    await send_invite_email(db, sender, user, url)
    return url


async def _invited_user(db: AsyncSession, raw: str) -> StaffUser:
    token, first_use = await use_token(db, raw, purposes={TokenPurpose.staff_invite}, consume=False)
    user = await db.get(StaffUser, token.target_id)
    if not first_use or user is None or _account_ready(user):
        raise _invalid_link()
    return user


@router.post("/invite/start", dependencies=[Depends(rate_limit("token_endpoints"))])
async def invite_start(body: InviteStartIn, db: AsyncSession = Depends(get_db)):
    user = await _invited_user(db, body.token)
    if not totp_required():
        return {"email": user.email, "name": user.name, "totp_required": False}
    secret: str | None = None
    if user.totp_secret:
        try:
            secret = decrypt_secret(user.totp_secret)
        except InvalidToken:
            logger.error("Cannot decrypt pending TOTP secret for staff user %s; regenerating", user.id)
    if secret is None:
        secret = new_totp_secret()
        user.totp_secret = encrypt_secret(secret)
        await db.commit()
    uri = provisioning_uri(secret, user.email)
    return {"email": user.email, "name": user.name, "totp_required": True, "totp_uri": uri, "totp_qr_svg": qr_svg(uri)}


@router.post("/invite/accept", status_code=204, dependencies=[Depends(rate_limit("token_endpoints"))])
async def invite_accept(body: InviteAcceptIn, request: Request, db: AsyncSession = Depends(get_db)):
    user = await _invited_user(db, body.token)
    if totp_required():
        if not user.totp_secret:
            raise _invalid_link()
        validate_password(body.password)
        try:
            secret = decrypt_secret(user.totp_secret)
        except InvalidToken:
            logger.error("Cannot decrypt pending TOTP secret for staff user %s", user.id)
            raise _invalid_link()
        if not await _claim_totp_step(db, user, totp_step(secret, body.code)):
            raise APIError(401, "INVALID_CODE", "That code is incorrect.")
        user.totp_enabled = True
    else:
        validate_password(body.password)
    user.password_hash = hash_password(body.password)
    await use_token(db, body.token, purposes={TokenPurpose.staff_invite})
    await record_audit(
        db, action="staff.invite_accepted", staff_user_id=user.id, target_type="staff_user",
        target_id=str(user.id), ip=client_ip(request),
    )
    await revoke_all_sessions(db, user.id)
    await db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- password reset

class ResetRequestIn(BaseModel):
    email: str


class ResetConfirmIn(BaseModel):
    token: str
    password: str


@router.post("/password-reset/request", status_code=202, dependencies=[Depends(rate_limit("token_endpoints"))])
async def password_reset_request(
    body: ResetRequestIn,
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    email = normalize_email(body.email)
    user = await db.scalar(select(StaffUser).where(StaffUser.email == email))
    if user is not None and user.is_active and _account_ready(user):
        await invalidate_tokens(db, target_id=user.id, purpose=TokenPurpose.password_reset)
        hours = get_config().get("tokens.reset_hours", 1)
        raw = await issue_token(
            db, purpose=TokenPurpose.password_reset, target_id=user.id, email=email,
            expires_at=_now() + timedelta(hours=hours),
        )
        await db.commit()
        await send_email(
            db, sender, to=email, template="password_reset",
            context={"link": _site_url("/dashboard/reset-password", raw), "name": user.name},
            related_type="staff_user", related_id=str(user.id),
        )
    return {"status": "check_email"}


@router.post("/password-reset/confirm", status_code=204, dependencies=[Depends(rate_limit("token_endpoints"))])
async def password_reset_confirm(body: ResetConfirmIn, request: Request, db: AsyncSession = Depends(get_db)):
    validate_password(body.password)
    token, first_use = await use_token(db, body.token, purposes={TokenPurpose.password_reset})
    user = await db.get(StaffUser, token.target_id)
    if not first_use or user is None or not user.is_active:
        raise _invalid_link()
    user.password_hash = hash_password(body.password)
    user.failed_logins = 0
    user.locked_until = None
    await revoke_all_sessions(db, user.id)
    await record_audit(
        db, action="staff.password_reset", staff_user_id=user.id, target_type="staff_user",
        target_id=str(user.id), ip=client_ip(request),
    )
    await db.commit()
    return Response(status_code=204)
