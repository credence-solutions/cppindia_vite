"""Data retention: purge stale unverified rows and old registrations; GDPR-style forget."""
import hashlib
import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.service import record_audit
from src.cfp.models import Proposal, ProposalStatus
from src.common.text import normalize_email
from src.config import get_config
from src.email.models import EmailLog, EmailPreference
from src.events.models import Event
from src.registrations.models import Registration, RegistrationStatus
from src.tokens.models import EmailToken

logger = logging.getLogger(__name__)


def registration_cutoff(now: datetime) -> datetime:
    """`retention.registration_months` is approximated as months * 365/12 days (12 months = 365 days)."""
    months = get_config().get("retention.registration_months", 12)
    return now - timedelta(days=round(months * 365 / 12))


async def _delete_tokens_for(db: AsyncSession, target_ids: list) -> None:
    # Every token pointing at a purged row goes, used or not: the row is gone.
    if target_ids:
        await db.execute(delete(EmailToken).where(EmailToken.target_id.in_(target_ids)))


async def purge_pending(db: AsyncSession, now: datetime) -> int:
    cutoff = now - timedelta(hours=get_config().get("retention.pending_hours", 48))
    reg_ids = (
        await db.scalars(
            select(Registration.id).where(
                Registration.status == RegistrationStatus.pending_verification,
                Registration.created_at < cutoff,
            )
        )
    ).all()
    prop_ids = (
        await db.scalars(
            select(Proposal.id).where(
                Proposal.status == ProposalStatus.pending_verification, Proposal.created_at < cutoff
            )
        )
    ).all()
    await _delete_tokens_for(db, [*reg_ids, *prop_ids])
    if reg_ids:
        await db.execute(delete(Registration).where(Registration.id.in_(reg_ids)))
    if prop_ids:
        await db.execute(delete(Proposal).where(Proposal.id.in_(prop_ids)))
    await db.flush()
    return len(reg_ids) + len(prop_ids)


async def purge_old_registrations(db: AsyncSession, now: datetime) -> int:
    """Archive the confirmed count of long-finished events, then delete their registrations."""
    events = (
        await db.scalars(
            select(Event).where(
                Event.ends_at < registration_cutoff(now), Event.archived_confirmed_count.is_(None)
            )
        )
    ).all()
    deleted = 0
    for event in events:
        event.archived_confirmed_count = await db.scalar(
            select(func.count()).select_from(Registration).where(
                Registration.event_id == event.id, Registration.status == RegistrationStatus.confirmed
            )
        )
        ids = (await db.scalars(select(Registration.id).where(Registration.event_id == event.id))).all()
        await _delete_tokens_for(db, list(ids))
        if ids:
            await db.execute(delete(Registration).where(Registration.id.in_(ids)))
        deleted += len(ids)
    await db.flush()
    return deleted


async def run_daily(db: AsyncSession, now: datetime) -> dict:
    counts = {
        "pending_purged": await purge_pending(db, now),
        "registrations_purged": await purge_old_registrations(db, now),
    }
    await record_audit(db, action="retention.run", staff_user_id=None, details=counts)
    await db.commit()
    return counts


def email_sha256(email: str) -> str:
    return hashlib.sha256(normalize_email(email).encode()).hexdigest()


async def forget_email(db: AsyncSession, email: str, *, delete_rows: bool) -> dict:
    """Count (and, if delete_rows, delete) everything held for the normalized email."""
    email = normalize_email(email)
    reg_ids = list((await db.scalars(select(Registration.id).where(Registration.email == email))).all())
    prop_ids = list((await db.scalars(select(Proposal.id).where(Proposal.email == email))).all())
    token_cond = EmailToken.email == email
    if reg_ids or prop_ids:
        token_cond = token_cond | EmailToken.target_id.in_([*reg_ids, *prop_ids])
    token_ids = list((await db.scalars(select(EmailToken.id).where(token_cond))).all())
    pref_ids = list((await db.scalars(select(EmailPreference.id).where(EmailPreference.email == email))).all())
    log_ids = list((await db.scalars(select(EmailLog.id).where(EmailLog.email == email))).all())
    counts = {
        "registrations": len(reg_ids),
        "proposals": len(prop_ids),
        "email_tokens": len(token_ids),
        "email_preferences": len(pref_ids),
        "email_log": len(log_ids),
    }
    if delete_rows:
        for model, ids in (
            (EmailToken, token_ids), (Registration, reg_ids), (Proposal, prop_ids),
            (EmailPreference, pref_ids), (EmailLog, log_ids),
        ):
            if ids:
                await db.execute(delete(model).where(model.id.in_(ids)))
        await record_audit(
            db, action="data.forget", staff_user_id=None, target_type="email",
            details={"email_sha256": email_sha256(email), **counts},
        )
        await db.commit()
    return counts
