import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timezone
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.text import normalize_email
from src.common.tokens import sign_value
from src.config import get_config
from src.email.models import (
    ChangedVia,
    EmailLog,
    EmailPreference,
    EmailStatus,
    SuppressedReason,
)
from src.email.sender import Attachment, EmailSender, OutgoingEmail
from src.email.templates import STAFF_TEMPLATES, TEMPLATES, render
from src.settings import get_settings

T = TypeVar("T")


def unsubscribe_token(email: str) -> str:
    return sign_value(
        f"{email}|announcements", secret=get_settings().unsubscribe_secret, salt="unsubscribe"
    )


async def get_preference(db: AsyncSession, email: str) -> EmailPreference | None:
    return (
        await db.execute(select(EmailPreference).where(EmailPreference.email == normalize_email(email)))
    ).scalar_one_or_none()


async def set_preference(
    db: AsyncSession,
    email: str,
    *,
    via: ChangedVia,
    opt_in: bool | None = None,
    suppressed: bool | None = None,
    reason: SuppressedReason | None = None,
) -> EmailPreference:
    email = normalize_email(email)
    pref = await get_preference(db, email)
    if pref is None:
        pref = EmailPreference(
            email=email, announcements_opt_in=False, suppressed=False, changed_via=via
        )
        db.add(pref)
    if opt_in is not None:
        pref.announcements_opt_in = opt_in
    if suppressed is not None:
        pref.suppressed = suppressed
        pref.suppressed_reason = reason if suppressed else None
    pref.changed_via = via
    pref.changed_at = datetime.now(timezone.utc)
    await db.flush()
    return pref


async def send_email(
    db: AsyncSession,
    sender: EmailSender,
    *,
    to: str,
    template: str,
    context: dict,
    related_type: str | None = None,
    related_id: str | None = None,
    attachments: Sequence[Attachment] = (),
    log_row: EmailLog | None = None,
    bypass_preferences: bool = False,
) -> EmailLog:
    """Every send goes through here. Call after the business commit; never raises on delivery failure."""
    kind = TEMPLATES[template]
    email = normalize_email(to)
    if log_row is None:
        log_row = EmailLog(
            email=email, template=template, related_type=related_type,
            related_id=related_id, status=EmailStatus.queued,
        )
        db.add(log_row)
    log_row.error = None

    pref = await get_preference(db, email)
    skip: EmailStatus | None = None
    if pref and pref.suppressed and template not in STAFF_TEMPLATES:
        skip = EmailStatus.skipped_suppressed
    elif kind == "optional" and not bypass_preferences and not (pref and pref.announcements_opt_in):
        skip = EmailStatus.skipped_preference
    if skip:
        log_row.status = skip
        await db.commit()
        return log_row

    settings = get_settings()
    ctx = dict(context)
    headers: dict[str, str] = {}
    if kind == "optional":
        token = unsubscribe_token(email)
        ctx["unsubscribe_url"] = f"{settings.site_base_url}/unsubscribe?t={token}"
        headers["List-Unsubscribe"] = (
            f"<{settings.api_base_url}/api/v1/public/unsubscribe/one-click?t={token}>"
        )
        headers["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"

    try:
        subject, text, html = render(template, ctx)
        message_id = await sender.deliver(
            OutgoingEmail(email, subject, text, html, headers, list(attachments))
        )
        log_row.status = EmailStatus.sent
        log_row.provider_message_id = message_id
    except Exception as exc:  # delivery must never break the caller
        log_row.status = EmailStatus.failed
        log_row.error = (str(exc) or type(exc).__name__)[:500]
    await db.commit()
    return log_row


async def deliver_batches(
    items: Sequence[T], send_one: Callable[[T], Awaitable[None]]
) -> None:
    cfg = get_config()
    size = max(1, int(cfg.get("announcements.batch_size", 50)))
    pause = cfg.get("announcements.batch_pause_seconds", 1)
    for start in range(0, len(items), size):
        if start:
            await asyncio.sleep(pause)
        for item in items[start : start + size]:
            await send_one(item)
