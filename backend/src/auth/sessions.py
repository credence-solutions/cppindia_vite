import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import StaffSession, StaffUser
from src.common.tokens import hash_token, new_token
from src.config import get_config
from src.settings import get_settings

COOKIE_NAME = "cppindia_session"
COOKIE_PATH = "/api"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lifetime() -> timedelta:
    return timedelta(hours=get_config().get("auth.session_hours", 12))


async def create_session(db: AsyncSession, user: StaffUser, *, ip: str, user_agent: str) -> tuple[str, str]:
    raw, id_hash = new_token()
    csrf, _ = new_token()
    db.add(
        StaffSession(
            id_hash=id_hash,
            staff_user_id=user.id,
            csrf_token=csrf,
            expires_at=_now() + _lifetime(),
            ip=ip[:64],
            user_agent=user_agent[:300],
        )
    )
    await db.flush()  # the caller owns the transaction and commits
    return raw, csrf


async def load_session(db: AsyncSession, raw: str) -> StaffSession | None:
    if not raw:
        return None
    sess = await db.get(StaffSession, hash_token(raw))
    if sess is None or sess.revoked_at is not None:
        return None
    now = _now()
    if sess.expires_at <= now:
        return None
    user = await db.get(StaffUser, sess.staff_user_id)
    if user is None or not user.is_active:
        return None
    sess.expires_at = now + _lifetime()
    # The only helper that commits: it runs in the auth dependency, before the
    # handler, and the sliding expiry must persist even on read-only GETs.
    await db.commit()
    return sess


async def revoke_all_sessions(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(StaffSession)
        .where(StaffSession.staff_user_id == user_id, StaffSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
    await db.flush()  # the caller commits


async def list_sessions(db: AsyncSession, user_id: uuid.UUID) -> list[StaffSession]:
    rows = await db.execute(
        select(StaffSession)
        .where(
            StaffSession.staff_user_id == user_id,
            StaffSession.revoked_at.is_(None),
            StaffSession.expires_at > _now(),
        )
        .order_by(StaffSession.created_at.desc())
    )
    return list(rows.scalars())


def set_session_cookie(response: Response, raw: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        raw,
        max_age=int(_lifetime().total_seconds()),
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )
