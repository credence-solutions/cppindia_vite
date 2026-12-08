import hmac
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import StaffUser
from src.auth.permissions import Role, has_permission, PERMISSIONS
from src.auth.sessions import COOKIE_NAME, load_session
from src.common.errors import APIError
from src.database import get_db

_SAFE_METHODS = {"GET", "HEAD"}


@dataclass
class CurrentStaff:
    id: uuid.UUID
    email: str
    name: str
    role: Role
    permissions: frozenset[str]
    session_id_hash: str


def _unauthenticated() -> APIError:
    return APIError(401, "UNAUTHENTICATED", "Authentication required.")


async def get_current_staff(request: Request, db: AsyncSession = Depends(get_db)) -> CurrentStaff:
    raw = request.cookies.get(COOKIE_NAME)
    sess = await load_session(db, raw) if raw else None
    if sess is None:
        raise _unauthenticated()
    user = await db.get(StaffUser, sess.staff_user_id)
    if user is None or not user.is_active:
        raise _unauthenticated()
    if request.method not in _SAFE_METHODS:
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent.encode(), sess.csrf_token.encode()):
            raise APIError(403, "CSRF_FAILED", "Missing or invalid CSRF token.")
    return CurrentStaff(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        permissions=PERMISSIONS[user.role],
        session_id_hash=sess.id_hash,
    )


def require_permission(perm: str) -> Callable:
    async def dependency(staff: CurrentStaff = Depends(get_current_staff)) -> CurrentStaff:
        if not has_permission(staff.role, perm):
            raise APIError(403, "FORBIDDEN", "You do not have permission to do this.")
        return staff

    dependency.__permission__ = perm  # type: ignore[attr-defined]
    return dependency
