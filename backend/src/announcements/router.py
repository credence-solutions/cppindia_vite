import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.announcements.models import Announcement, AnnouncementStatus
from src.announcements.schemas import AnnouncementIn, AnnouncementPatch, SendIn
from src.announcements.service import (
    check_links, count_recipients, email_context, queue_recipients, run_announcement,
)
from src.audit.service import record_audit
from src.auth.dependencies import CurrentStaff, require_permission
from src.common.errors import APIError
from src.common.request import client_ip
from src.database import get_db
from src.email.sender import EmailSender, get_email_sender
from src.email.service import send_email

router = APIRouter(prefix="/api/v1/admin", tags=["admin-announcements"])
PERM = "announcement.send"


def _payload(a: Announcement, recipient_count: int | None) -> dict:
    return {
        "id": a.id,
        "subject": a.subject,
        "body_text": a.body_text,
        "status": a.status.value,
        "created_by": a.created_by,
        "sent_by": a.sent_by,
        "sent_at": a.sent_at,
        "created_at": a.created_at,
        "recipient_count": recipient_count,
    }


async def _view(db: AsyncSession, a: Announcement) -> dict:
    live = await count_recipients(db) if a.status == AnnouncementStatus.draft else a.recipient_count
    return _payload(a, live)


async def _get(db: AsyncSession, announcement_id: uuid.UUID, *, lock: bool = False) -> Announcement:
    stmt = select(Announcement).where(Announcement.id == announcement_id)
    if lock:
        stmt = stmt.with_for_update()
    a = await db.scalar(stmt)
    if a is None:
        raise APIError(404, "NOT_FOUND", "Announcement not found.")
    return a


def _require_draft(a: Announcement) -> None:
    if a.status != AnnouncementStatus.draft:
        raise APIError(409, "NOT_DRAFT", "Only a draft can be changed or sent.")


@router.get("/announcements")
async def list_announcements(
    _: CurrentStaff = Depends(require_permission(PERM)), db: AsyncSession = Depends(get_db)
):
    rows = await db.scalars(select(Announcement).order_by(Announcement.created_at.desc(), Announcement.id))
    return [await _view(db, a) for a in rows]


@router.post("/announcements", status_code=201)
async def create_announcement(
    body: AnnouncementIn,
    request: Request,
    staff: CurrentStaff = Depends(require_permission(PERM)),
    db: AsyncSession = Depends(get_db),
):
    check_links(body.body_text)
    a = Announcement(subject=body.subject, body_text=body.body_text, created_by=staff.id)
    db.add(a)
    await db.flush()
    await record_audit(
        db, action="announcement.create", staff_user_id=staff.id, target_type="announcement",
        target_id=str(a.id), ip=client_ip(request),
    )
    await db.commit()
    return await _view(db, a)


@router.get("/announcements/{announcement_id}")
async def get_announcement(
    announcement_id: uuid.UUID,
    _: CurrentStaff = Depends(require_permission(PERM)),
    db: AsyncSession = Depends(get_db),
):
    return await _view(db, await _get(db, announcement_id))


@router.patch("/announcements/{announcement_id}")
async def update_announcement(
    announcement_id: uuid.UUID,
    body: AnnouncementPatch,
    request: Request,
    staff: CurrentStaff = Depends(require_permission(PERM)),
    db: AsyncSession = Depends(get_db),
):
    a = await _get(db, announcement_id, lock=True)
    _require_draft(a)
    if body.body_text is not None:
        check_links(body.body_text)
        a.body_text = body.body_text
    if body.subject is not None:
        a.subject = body.subject
    await record_audit(
        db, action="announcement.update", staff_user_id=staff.id, target_type="announcement",
        target_id=str(a.id), ip=client_ip(request),
    )
    await db.commit()
    return await _view(db, a)


@router.post("/announcements/{announcement_id}/test")
async def send_test(
    announcement_id: uuid.UUID,
    staff: CurrentStaff = Depends(require_permission(PERM)),
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    a = await _get(db, announcement_id)
    log = await send_email(
        db, sender, to=staff.email, template="announcement", context=email_context(a),
        related_type="announcement_test", related_id=str(a.id), bypass_preferences=True,
    )
    return {"status": log.status.value}


@router.post("/announcements/{announcement_id}/send", status_code=202)
async def send_announcement(
    announcement_id: uuid.UUID,
    body: SendIn,
    request: Request,
    background: BackgroundTasks,
    staff: CurrentStaff = Depends(require_permission(PERM)),
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    if body.confirm != "SEND":
        raise APIError(422, "CONFIRMATION_REQUIRED", "Type SEND to confirm.", {"confirm": "Type SEND to confirm."})
    a = await _get(db, announcement_id, lock=True)
    _require_draft(a)
    a.status = AnnouncementStatus.sending
    a.sent_by = staff.id
    a.recipient_count = await queue_recipients(db, a)
    await record_audit(
        db, action="announcement.send", staff_user_id=staff.id, target_type="announcement",
        target_id=str(a.id), details={"recipients": a.recipient_count}, ip=client_ip(request),
    )
    await db.commit()
    background.add_task(run_announcement, a.id, sender=sender)
    return {"recipients": a.recipient_count}
