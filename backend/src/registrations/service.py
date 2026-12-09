import ipaddress
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.errors import APIError
from src.common.rate_limit import check_address_limit
from src.common.text import greeting_name
from src.config import get_config
from src.email.models import ChangedVia, EmailLog
from src.email.sender import Attachment, EmailSender
from src.email.service import send_email, set_preference
from src.events.models import Event
from src.events.service import confirmed_count, format_ist, get_event, registration_status
from src.public.verify import register_verifier
from src.registrations.ics import build_ics
from src.registrations.models import Registration, RegistrationStatus
from src.registrations.schemas import RegistrationIn
from src.settings import get_settings
from src.tokens.models import EmailToken, TokenPurpose
from src.tokens.service import invalidate_tokens, issue_token, use_token

NOT_OPEN_MESSAGES = {
    "closed": "Registration has closed.",
    "full": "This event is full.",
    "not_started": "Registration hasn't opened yet.",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _site() -> str:
    return get_settings().site_base_url.rstrip("/")


def _valid_ip(ip: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address(ip)) if ip else None
    except ValueError:
        return None


def _invalid() -> APIError:
    return APIError(400, "TOKEN_INVALID", "This link isn't valid.")


async def registration_info(db: AsyncSession, event_id: str) -> dict:
    event = await get_event(db, event_id)
    if event is None:
        raise APIError(404, "EVENT_NOT_FOUND", "Event not found.")
    status = registration_status(event, _now(), await confirmed_count(db, event.id))
    return {
        "status": status,
        "title": event.title,
        "starts_at": event.starts_at,
        "ends_at": event.ends_at,
        "location_text": event.location_text,
    }


async def _issue_verify_token(db: AsyncSession, reg: Registration) -> str:
    await invalidate_tokens(db, target_id=reg.id, purpose=TokenPurpose.verify_registration)
    return await issue_token(
        db,
        purpose=TokenPurpose.verify_registration,
        target_id=reg.id,
        email=reg.email,
        expires_at=_now() + timedelta(hours=get_config().get("tokens.verify_hours")),
    )


async def _issue_cancel_token(db: AsyncSession, reg: Registration, event: Event) -> str:
    return await issue_token(
        db,
        purpose=TokenPurpose.cancel_registration,
        target_id=reg.id,
        email=reg.email,
        expires_at=event.ends_at,
    )


async def _find_active(db: AsyncSession, event_id: str, email: str) -> Registration | None:
    return await db.scalar(
        select(Registration)
        .where(
            Registration.event_id == event_id,
            Registration.email == email,
            Registration.status != RegistrationStatus.cancelled,
        )
        .with_for_update()
    )


def _apply_fields(reg: Registration, body: RegistrationIn, ip: str | None) -> None:
    reg.name = body.name
    reg.organisation = body.organisation
    reg.experience_level = body.experience_level
    reg.heard_from = body.heard_from
    reg.coc_accepted_at = _now()
    reg.recording_consent = body.recording_consent
    reg.announcements_opt_in_requested = body.announcements_opt_in
    reg.submit_ip = _valid_ip(ip)


async def submit_registration(
    db: AsyncSession, sender: EmailSender, event_id: str, body: RegistrationIn, ip: str | None
) -> None:
    event = await get_event(db, event_id)
    if event is None:
        raise APIError(404, "EVENT_NOT_FOUND", "Event not found.")
    status = registration_status(event, _now(), await confirmed_count(db, event.id))
    if status != "open":
        raise APIError(409, "REGISTRATION_NOT_OPEN", NOT_OPEN_MESSAGES[status])

    mail: tuple[str, dict, Registration] | None = None
    reg = await _find_active(db, event.id, body.email)
    # Decide before touching anything: over the per-address limit no mail goes out, so a
    # pending row and its live verify link must be left exactly as they are.
    allowed = check_address_limit(body.email)
    if reg is not None and reg.status == RegistrationStatus.confirmed:
        raw = await _issue_cancel_token(db, reg, event)
        mail = (
            "already_registered",
            {
                "event_title": event.title,
                "starts_at_ist": format_ist(event.starts_at),
                "cancel_link": f"{_site()}/cancel?t={raw}",
            },
            reg,
        )
    elif reg is not None:
        if not allowed:
            await db.rollback()  # release the row lock; same 202, nothing changed
            return
        _apply_fields(reg, body, ip)
        reg.created_at = _now()  # a fresh link was just mailed: restart the pending-purge clock
        raw = await _issue_verify_token(db, reg)
        mail = ("verify_registration", {"event_title": event.title, "link": f"{_site()}/verify?t={raw}"}, reg)
    else:
        reg = Registration(
            event_id=event.id, email=body.email, status=RegistrationStatus.pending_verification
        )
        _apply_fields(reg, body, ip)
        try:
            async with db.begin_nested():
                db.add(reg)
                await db.flush()
        except IntegrityError:
            # A concurrent submit for the same address won the race: same 202, no second mail.
            await db.commit()
            return
        raw = await _issue_verify_token(db, reg)
        mail = ("verify_registration", {"event_title": event.title, "link": f"{_site()}/verify?t={raw}"}, reg)
    await db.commit()

    template, context, reg = mail
    if allowed:
        await send_email(
            db,
            sender,
            to=body.email,
            template=template,
            context=context,
            related_type="registration",
            related_id=str(reg.id),
        )


async def send_registration_confirmed(
    db: AsyncSession, sender: EmailSender, reg: Registration, event: Event, raw_cancel_token: str
) -> EmailLog:
    """Send the confirmation mail (with .ics). Call after the business commit."""
    ics = build_ics(event, f"{reg.id}@cppindia.co.in")
    return await send_email(
        db,
        sender,
        to=reg.email,
        template="registration_confirmed",
        context={
            "name": greeting_name(reg.name),
            "event_title": event.title,
            "starts_at_ist": format_ist(event.starts_at),
            "location_text": event.location_text,
            "cancel_link": f"{_site()}/cancel?t={raw_cancel_token}",
        },
        related_type="registration",
        related_id=str(reg.id),
        attachments=[Attachment("cppindia-event.ics", ics, "text/calendar")],
    )


async def confirm_registration(
    db: AsyncSession, sender: EmailSender, token: EmailToken, first_use: bool
) -> dict:
    reg = await db.scalar(
        select(Registration).where(Registration.id == token.target_id).with_for_update()
    )
    if reg is None:
        raise _invalid()
    if not first_use or reg.status != RegistrationStatus.pending_verification:
        if reg.status != RegistrationStatus.confirmed:
            raise _invalid()
        return {"kind": "registration", "result": "already_confirmed"}
    # Lock the event so concurrent confirms are counted one at a time.
    event = await db.scalar(
        select(Event)
        .where(Event.id == reg.event_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    status = registration_status(event, _now(), await confirmed_count(db, event.id))
    if status in ("closed", "full"):
        await db.execute(delete(Registration).where(Registration.id == reg.id))
        await db.commit()
        return {"kind": "registration", "result": status}
    reg.status = RegistrationStatus.confirmed
    reg.verified_at = _now()
    if reg.announcements_opt_in_requested:
        await set_preference(db, reg.email, via=ChangedVia.form, opt_in=True)
    raw = await _issue_cancel_token(db, reg, event)
    await db.commit()
    await send_registration_confirmed(db, sender, reg, event, raw)
    return {"kind": "registration", "result": "confirmed"}


register_verifier(TokenPurpose.verify_registration, confirm_registration)


async def cancel_registration(db: AsyncSession, raw_token: str) -> dict:
    token, _ = await use_token(
        db, raw_token, purposes={TokenPurpose.cancel_registration}, consume=False
    )
    reg = await db.scalar(
        select(Registration).where(Registration.id == token.target_id).with_for_update()
    )
    if reg is None:
        raise _invalid()
    if reg.status == RegistrationStatus.cancelled:
        return {"result": "already_cancelled"}
    event = await get_event(db, reg.event_id)
    if event.ends_at <= _now():
        raise APIError(409, "EVENT_ENDED", "This event has already ended.")
    if reg.status != RegistrationStatus.confirmed:
        raise _invalid()
    reg.status = RegistrationStatus.cancelled
    reg.cancelled_at = _now()
    token.used_at = _now()
    await db.commit()
    return {"result": "cancelled"}
