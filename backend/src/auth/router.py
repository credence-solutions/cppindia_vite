import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import CurrentStaff, get_current_staff
from src.auth.models import StaffSession
from src.auth.sessions import clear_session_cookie, list_sessions
from src.common.errors import APIError
from src.database import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


async def _session_row(db: AsyncSession, staff: CurrentStaff) -> StaffSession:
    sess = await db.get(StaffSession, staff.session_id_hash)
    assert sess is not None
    return sess


@router.get("/me")
async def me(staff: CurrentStaff = Depends(get_current_staff), db: AsyncSession = Depends(get_db)):
    sess = await _session_row(db, staff)
    return {
        "id": str(staff.id),
        "email": staff.email,
        "name": staff.name,
        "role": staff.role.value,
        "permissions": sorted(staff.permissions),
        "csrf_token": sess.csrf_token,
    }


@router.post("/logout")
async def logout(
    response: Response, staff: CurrentStaff = Depends(get_current_staff), db: AsyncSession = Depends(get_db)
):
    await db.execute(
        update(StaffSession)
        .where(StaffSession.id_hash == staff.session_id_hash)
        .values(revoked_at=datetime.now(timezone.utc))
    )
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
