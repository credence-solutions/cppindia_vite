import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timezone
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.text import normalize_email, single_address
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

logger = logging.getLogger(__name__)

_ADDRESS_RE = re.compile(r"\S+@\S+")
_INVALID_RECIPIENT = "Invalid recipient address."


def safe_error(exc: BaseException) -> str:
    """Exception class + SMTP code(s) + message, with every address redacted.

    The log's `error` is visible to moderators, so it must never carry an address.
    """
    codes: list[str] = []
    code = getattr(exc, "smtp_code", None)
    if code is not None:
        codes.append(str(code))
    recipients = getattr(exc, "recipients", None)
    if isinstance(recipients, dict):
        codes.extend(str(v[0]) for v in recipients.values() if isinstance(v, tuple) and v)
    text = str(exc)
    if isinstance(recipients, dict):
        text = ""  # the str() of SMTPRecipientsRefused is the recipients dict itself
    else:
        detail = getattr(exc, "smtp_error", None)
        if isinstance(detail, bytes):
            text = detail.decode("utf-8", "replace")
    text = _ADDRESS_RE.sub("[redacted]", " ".join(text.split()))
    parts = [type(exc).__name__]
    if codes:
        parts.append(" ".join(dict.fromkeys(codes)))
    out = " ".join(parts)
    if text:
        out = f"{out}: {text}"
    return out[:500]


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
    valid = single_address(to)
    # An invalid value is logged (whitespace collapsed, so no CR/LF) but never delivered.
    email = valid or " ".join(normalize_email(to or "").split())[:320]
    if log_row is None:
        log_row = EmailLog(
            email=email, template=template, related_type=related_type,
            related_id=related_id, status=EmailStatus.queued,
        )
        db.add(log_row)
    log_row.error = None
    if valid is None:
        log_row.status = EmailStatus.failed
        log_row.error = _INVALID_RECIPIENT
        logger.warning("Email %s not sent: invalid recipient address", template)
        await db.commit()
        return log_row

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
    except Exception as exc:  # a template bug: loud in the logs, never breaks the caller
        logger.exception("Email template %s failed to render", template)
        log_row.status = EmailStatus.failed
        log_row.error = safe_error(exc)
        await db.commit()
        return log_row
    try:
        message_id = await sender.deliver(
            OutgoingEmail(email, subject, text, html, headers, list(attachments))
        )
        log_row.status = EmailStatus.sent
        log_row.provider_message_id = message_id
    except Exception as exc:  # delivery must never break the caller
        log_row.status = EmailStatus.failed
        log_row.error = safe_error(exc)
        logger.warning("Email %s delivery failed: %s", template, log_row.error)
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
