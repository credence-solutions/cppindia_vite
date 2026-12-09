import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Request
from fastapi.responses import Response
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.service import record_audit
from src.auth.dependencies import CurrentStaff, require_permission
from src.common.csv_safe import to_csv
from src.common.errors import APIError
from src.common.links import is_allowed_url
from src.common.request import client_ip
from src.common.text import clean_name, greeting_name
from src.config import get_config
from src.database import SessionLocal, get_db
from src.email.bulk import deliver_batches
from src.email.models import EmailLog
from src.email.resend import register_resender
from src.email.sender import EmailSender, get_email_sender
from src.email.service import send_email
from src.events.models import Event
from src.events.service import confirmed_count, format_ist
from src.registrations.models import Registration, RegistrationStatus
from src.registrations.service import _issue_cancel_token, _site, send_registration_confirmed

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["admin-events"])

EVENT_ID = Path(pattern=r"^[a-z0-9-]{3,100}$")
NOTICE_TEMPLATES = {"reminder": "event_reminder", "updated": "event_updated", "cancelled": "event_cancelled"}
CSV_HEADER = ["name", "email", "organisation", "experience_level", "heard_from", "status", "registered_at"]


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    registration_opens_at: AwareDatetime | None = None
    registration_closes_at: AwareDatetime | None = None
    registration_enabled: bool
    capacity: int | None = Field(default=None, ge=1)
    join_url: str | None = Field(default=None, max_length=500)
    location_text: str = Field(min_length=1, max_length=120)


class RecipientsIn(BaseModel):
    expected_recipients: int = Field(ge=0)


class NotifyChangeIn(RecipientsIn):
    kind: Literal["updated", "cancelled"]


def _invalid(field: str, message: str) -> APIError:
    return APIError(422, "VALIDATION_ERROR", "Invalid request", {field: message})


def _event_payload(e: Event) -> dict:
    return {
        "id": e.id,
        "title": e.title,
        "starts_at": e.starts_at,
        "ends_at": e.ends_at,
        "registration_opens_at": e.registration_opens_at,
        "registration_closes_at": e.registration_closes_at,
        "registration_enabled": e.registration_enabled,
        "capacity": e.capacity,
        "join_url": e.join_url,
        "location_text": e.location_text,
    }


async def _get_event(db: AsyncSession, event_id: str) -> Event:
    event = await db.get(Event, event_id)
    if event is None:
        raise APIError(404, "EVENT_NOT_FOUND", "Event not found.")
    return event


@router.get("/events")
async def list_events(
    _: CurrentStaff = Depends(require_permission("registration.view")), db: AsyncSession = Depends(get_db)
):
    counts: dict[str, dict[str, int]] = {}
    grouped = await db.execute(
        select(Registration.event_id, Registration.status, func.count()).group_by(
            Registration.event_id, Registration.status
        )
    )
    for event_id, status, n in grouped.all():
        counts.setdefault(event_id, {})[status] = n
    now = datetime.now(timezone.utc)
    events = await db.scalars(select(Event).order_by(Event.starts_at.desc(), Event.id))
    out = []
    for e in events:
        c = counts.get(e.id, {})
        out.append(
            {
                "id": e.id,
                "title": e.title,
                "starts_at": e.starts_at,
                "registration_enabled": e.registration_enabled,
                "capacity": e.capacity,
                "counts": {
                    "confirmed": c.get(RegistrationStatus.confirmed, 0),
                    "pending": c.get(RegistrationStatus.pending_verification, 0),
                    "cancelled": c.get(RegistrationStatus.cancelled, 0),
                },
                "is_past": e.ends_at < now,
            }
        )
    return out


@router.get("/events/{event_id}")
async def get_event_detail(
    event_id: str = EVENT_ID,
    _: CurrentStaff = Depends(require_permission("registration.view")),
    db: AsyncSession = Depends(get_db),
):
    return _event_payload(await _get_event(db, event_id))


@router.put("/events/{event_id}")
async def upsert_event(
    body: EventIn,
    request: Request,
    event_id: str = EVENT_ID,
    staff: CurrentStaff = Depends(require_permission("event.manage")),
    db: AsyncSession = Depends(get_db),
):
    if body.ends_at <= body.starts_at:
        raise _invalid("ends_at", "The end must be after the start.")
    if (
        body.registration_opens_at
        and body.registration_closes_at
        and body.registration_closes_at <= body.registration_opens_at
    ):
        raise _invalid("registration_closes_at", "Closing time must be after the opening time.")
    join_url = (body.join_url or "").strip() or None
    if join_url and not is_allowed_url(join_url, get_config().get("links.allowed_domains", [])):
        raise _invalid("join_url", "This link isn't from an allowed domain.")

    event = await db.scalar(select(Event).where(Event.id == event_id).with_for_update())
    time_changed = False
    if event is None:
        event = Event(id=event_id)
        db.add(event)
    else:
        time_changed = event.starts_at != body.starts_at or event.ends_at != body.ends_at
    event.title = body.title
    event.starts_at = body.starts_at
    event.ends_at = body.ends_at
    event.registration_opens_at = body.registration_opens_at
    event.registration_closes_at = body.registration_closes_at
    event.registration_enabled = body.registration_enabled
    event.capacity = body.capacity
    event.join_url = join_url
    event.location_text = body.location_text
    await db.flush()
    await record_audit(
        db, action="event.upsert", staff_user_id=staff.id, target_type="event", target_id=event.id,
        details={"time_changed": time_changed}, ip=client_ip(request),
    )
    await db.commit()
    return {
        "event": _event_payload(event),
        "time_changed": time_changed,
        "confirmed_count": await confirmed_count(db, event.id),
    }


@router.get("/events/{event_id}/registrations")
async def list_registrations(
    event_id: str = EVENT_ID,
    _: CurrentStaff = Depends(require_permission("registration.view")),
    db: AsyncSession = Depends(get_db),
):
    await _get_event(db, event_id)
    rows = await db.scalars(
        select(Registration).where(Registration.event_id == event_id).order_by(Registration.created_at, Registration.id)
    )
    return [
        {
            "name": r.name,
            "organisation": r.organisation,
            "experience_level": r.experience_level.value if r.experience_level else None,
            "status": r.status.value,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.get("/events/{event_id}/registrations.csv")
async def export_registrations(
    request: Request,
    event_id: str = EVENT_ID,
    staff: CurrentStaff = Depends(require_permission("registration.export")),
    db: AsyncSession = Depends(get_db),
):
    await _get_event(db, event_id)
    regs = (
        await db.scalars(
            select(Registration)
            .where(
                Registration.event_id == event_id,
                Registration.status.in_([RegistrationStatus.confirmed, RegistrationStatus.cancelled]),
            )
            .order_by(Registration.created_at, Registration.id)
        )
    ).all()
    body = to_csv(
        CSV_HEADER,
        (
            [
                r.name, r.email, r.organisation,
                r.experience_level.value if r.experience_level else "",
                r.heard_from, r.status.value,
                r.created_at.astimezone(timezone.utc).isoformat(),
            ]
            for r in regs
        ),
    )
    await record_audit(
        db, action="registration.export", staff_user_id=staff.id, target_type="event",
        target_id=event_id, details={"rows": len(regs)}, ip=client_ip(request),
    )
    await db.commit()
    return Response(
        body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{event_id}-registrations.csv"'},
    )


# --- reminders and change notices ---


async def _send_notice(
    db: AsyncSession, sender: EmailSender, kind: str, reg: Registration, event: Event
) -> EmailLog:
    """Only the cleaned name, event facts, an admin-entered allowlisted join link and a cancel link."""
    template = NOTICE_TEMPLATES[kind]
    context: dict = {"name": greeting_name(clean_name(reg.name)), "event_title": event.title}
    if kind != "cancelled":
        raw = await _issue_cancel_token(db, reg, event)
        await db.commit()
        context["starts_at_ist"] = format_ist(event.starts_at)
        context["cancel_link"] = f"{_site()}/cancel?t={raw}"
        if kind == "reminder":
            context["join_url"] = event.join_url
        else:
            context["location_text"] = event.location_text
    return await send_email(
        db, sender, to=reg.email, template=template, context=context,
        related_type="registration", related_id=str(reg.id),
    )


async def send_event_notices(
    kind: str, event_id: str, sender: EmailSender, session_factory: Callable = SessionLocal
) -> None:
    """Background job: opens its own session and mails every confirmed registration in batches."""
    async with session_factory() as db:
        event = await db.get(Event, event_id)
        if event is None:
            return
        regs = (
            await db.scalars(
                select(Registration)
                .where(Registration.event_id == event_id, Registration.status == RegistrationStatus.confirmed)
                .order_by(Registration.created_at, Registration.id)
            )
        ).all()

        async def send_one(reg: Registration) -> None:
            try:
                await db.refresh(reg)
                if reg.status != RegistrationStatus.confirmed:
                    return
                await _send_notice(db, sender, kind, reg, event)
            except Exception:
                await db.rollback()
                logger.exception("event notice failed for registration %s", reg.id)

        await deliver_batches(regs, send_one)


async def _schedule(
    kind: str,
    event_id: str,
    expected: int,
    action: str,
    details: dict,
    request: Request,
    staff: CurrentStaff,
    db: AsyncSession,
    sender: EmailSender,
    background: BackgroundTasks,
) -> dict:
    event = await _get_event(db, event_id)
    live = await confirmed_count(db, event_id)
    if expected != live:
        raise APIError(
            409, "RECIPIENTS_CHANGED",
            f"The number of confirmed registrations is now {live}; please review and try again.",
        )
    if kind == "cancelled":
        event.registration_enabled = False
        details = {**details, "registration_disabled": True}
    await record_audit(
        db, action=action, staff_user_id=staff.id, target_type="event", target_id=event_id,
        details={**details, "recipients": live}, ip=client_ip(request),
    )
    await db.commit()
    background.add_task(send_event_notices, kind, event_id, sender, SessionLocal)
    return {"recipients": live}


@router.post("/events/{event_id}/reminder", status_code=202)
async def send_reminder(
    body: RecipientsIn,
    request: Request,
    background: BackgroundTasks,
    event_id: str = EVENT_ID,
    staff: CurrentStaff = Depends(require_permission("event.manage")),
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    return await _schedule(
        "reminder", event_id, body.expected_recipients, "event.reminder", {}, request, staff, db, sender, background
    )


@router.post("/events/{event_id}/notify-change", status_code=202)
async def notify_change(
    body: NotifyChangeIn,
    request: Request,
    background: BackgroundTasks,
    event_id: str = EVENT_ID,
    staff: CurrentStaff = Depends(require_permission("event.manage")),
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    return await _schedule(
        body.kind, event_id, body.expected_recipients, "event.notify_change", {"kind": body.kind},
        request, staff, db, sender, background,
    )


# --- resenders (used by POST /email-log/{id}/resend) ---


async def _load_registration(db: AsyncSession, related_id: str) -> tuple[Registration, Event]:
    try:
        rid = uuid.UUID(related_id)
    except ValueError:
        raise APIError(404, "NOT_FOUND", "Registration not found.")
    reg = await db.get(Registration, rid)
    if reg is None:
        raise APIError(404, "NOT_FOUND", "Registration not found.")
    return reg, await db.get(Event, reg.event_id)


async def resend_registration_confirmed(db: AsyncSession, sender: EmailSender, related_id: str) -> EmailLog:
    reg, event = await _load_registration(db, related_id)
    if reg.status != RegistrationStatus.confirmed:
        raise APIError(409, "NOT_RESENDABLE", "This registration is no longer confirmed.")
    raw = await _issue_cancel_token(db, reg, event)
    await db.commit()
    return await send_registration_confirmed(db, sender, reg, event, raw)


async def resend_event_reminder(db: AsyncSession, sender: EmailSender, related_id: str) -> EmailLog:
    reg, event = await _load_registration(db, related_id)
    if reg.status != RegistrationStatus.confirmed:
        raise APIError(409, "NOT_RESENDABLE", "This registration is no longer confirmed.")
    return await _send_notice(db, sender, "reminder", reg, event)


register_resender("registration_confirmed", "registration", "event.manage", resend_registration_confirmed)
register_resender("event_reminder", "registration", "event.manage", resend_event_reminder)
