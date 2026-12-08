import logging
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.announcements.models import Announcement, AnnouncementStatus
from src.common.errors import APIError
from src.common.links import find_disallowed_links
from src.config import get_config
from src.database import SessionLocal
from src.email.models import EmailLog, EmailPreference, EmailStatus
from src.email.sender import EmailSender, get_email_sender
from src.email.service import deliver_batches, send_email

logger = logging.getLogger(__name__)


def check_links(body_text: str) -> None:
    bad = find_disallowed_links(body_text, get_config().get("links.allowed_domains", []))
    if bad:
        raise APIError(
            422, "DISALLOWED_LINKS", "The body links to domains that aren't allowed.",
            {"body_text": "Not allowed: " + ", ".join(dict.fromkeys(bad))},
        )


def email_context(a: Announcement) -> dict:
    text = a.body_text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return {"subject": a.subject, "body_text": text, "paragraphs": paragraphs}


def _recipient_filter():
    return (EmailPreference.announcements_opt_in.is_(True), EmailPreference.suppressed.is_(False))


async def count_recipients(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(EmailPreference).where(*_recipient_filter())) or 0


async def queue_recipients(db: AsyncSession, a: Announcement) -> int:
    emails = (
        await db.scalars(select(EmailPreference.email).where(*_recipient_filter()).order_by(EmailPreference.email))
    ).all()
    for email in emails:
        db.add(EmailLog(email=email, template="announcement", status=EmailStatus.queued, announcement_id=a.id))
    await db.flush()
    return len(emails)


async def run_announcement(
    announcement_id: uuid.UUID,
    session_factory: Callable = SessionLocal,
    sender: EmailSender | None = None,
) -> None:
    """Background job: sends the still-queued rows in batches, then marks the announcement sent."""
    sender = sender or get_email_sender()
    async with session_factory() as db:
        a = await db.get(Announcement, announcement_id)
        if a is None or a.status != AnnouncementStatus.sending:
            return
        ctx = email_context(a)
        ids = (
            await db.scalars(
                select(EmailLog.id)
                .where(EmailLog.announcement_id == announcement_id, EmailLog.status == EmailStatus.queued)
                .order_by(EmailLog.created_at, EmailLog.id)
            )
        ).all()

        async def send_one(log_id: uuid.UUID) -> None:
            try:
                # Claim the row; a concurrent run holding it (or already done) means skip.
                row = await db.scalar(
                    select(EmailLog)
                    .where(EmailLog.id == log_id, EmailLog.status == EmailStatus.queued)
                    .with_for_update(skip_locked=True)
                    .execution_options(populate_existing=True)
                )
                if row is None:
                    await db.rollback()
                    return
                await send_email(db, sender, to=row.email, template="announcement", context=ctx, log_row=row)
            except Exception:
                await db.rollback()
                logger.exception("announcement email failed for log row %s", log_id)

        await deliver_batches(ids, send_one)

        remaining = await db.scalar(
            select(func.count()).select_from(EmailLog).where(
                EmailLog.announcement_id == announcement_id, EmailLog.status == EmailStatus.queued
            )
        )
        if not remaining:
            a = await db.get(Announcement, announcement_id, populate_existing=True)
            a.status = AnnouncementStatus.sent
            a.sent_at = datetime.now(timezone.utc)
            await db.commit()


async def resume_announcements() -> None:
    async with SessionLocal() as db:
        ids = (
            await db.scalars(select(Announcement.id).where(Announcement.status == AnnouncementStatus.sending))
        ).all()
    for announcement_id in ids:
        try:
            await run_announcement(announcement_id, SessionLocal, get_email_sender())
        except Exception:
            logger.exception("could not resume announcement %s", announcement_id)
