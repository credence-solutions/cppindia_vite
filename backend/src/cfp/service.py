import ipaddress
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.cfp.models import CfpCall, Proposal, ProposalStatus, cfp_is_open
from src.cfp.schemas import ProposalIn
from src.common.errors import APIError
from src.common.rate_limit import check_address_limit
from src.common.text import greeting_name
from src.config import get_config
from src.email.models import ChangedVia
from src.email.sender import EmailSender
from src.email.service import send_email, set_preference
from src.public.verify import register_verifier
from src.settings import get_settings
from src.tokens.models import EmailToken, TokenPurpose
from src.tokens.service import invalidate_tokens, issue_token, use_token

WITHDRAWABLE = (
    ProposalStatus.submitted,
    ProposalStatus.maybe,
    ProposalStatus.accepted,
    ProposalStatus.rejected,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _site() -> str:
    return get_settings().site_base_url.rstrip("/")


def _valid_ip(ip: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address(ip)) if ip else None
    except ValueError:
        return None


async def get_call(db: AsyncSession, slug: str) -> CfpCall | None:
    return await db.scalar(select(CfpCall).where(CfpCall.slug == slug))


async def list_open_calls(db: AsyncSession) -> list[CfpCall]:
    now = _now()
    calls = (await db.scalars(select(CfpCall).order_by(CfpCall.created_at))).all()
    return [c for c in calls if cfp_is_open(c, now)]


async def submit_proposal(
    db: AsyncSession, sender: EmailSender, slug: str, body: ProposalIn, ip: str | None
) -> None:
    call = await get_call(db, slug)
    if call is None or not cfp_is_open(call, _now()):
        raise APIError(409, "CFP_CLOSED", "This call for speakers is closed.")
    # Serialise concurrent submissions for the same call so the limit can't be raced past.
    await db.execute(select(CfpCall.id).where(CfpCall.id == call.id).with_for_update())
    count = await db.scalar(
        select(func.count())
        .select_from(Proposal)
        .where(
            Proposal.cfp_call_id == call.id,
            Proposal.email == body.email,
            Proposal.status != ProposalStatus.withdrawn,
        )
    )
    if count >= call.max_per_email:
        raise APIError(
            409, "PROPOSAL_LIMIT", "You've reached the maximum number of proposals for this call."
        )
    proposal = Proposal(
        cfp_call_id=call.id,
        email=body.email,
        speaker_name=body.name,
        title=body.title,
        abstract=body.abstract,
        format=body.format,
        level=body.level,
        bio=body.bio,
        co_speakers=body.co_speakers,
        previous_talks_url=str(body.previous_talks_url) if body.previous_talks_url else None,
        topics=body.topics,
        status=ProposalStatus.pending_verification,
        coc_accepted_at=_now(),
        recording_consent=body.recording_consent,
        announcements_opt_in_requested=body.announcements_opt_in,
        submit_ip=_valid_ip(ip),
    )
    db.add(proposal)
    await db.flush()
    raw = await issue_token(
        db,
        purpose=TokenPurpose.verify_proposal,
        target_id=proposal.id,
        email=body.email,
        expires_at=_now() + timedelta(hours=get_config().get("tokens.verify_hours")),
    )
    await db.commit()
    if check_address_limit(body.email):
        await send_email(
            db,
            sender,
            to=body.email,
            template="verify_proposal",
            context={"cfp_title": call.title, "link": f"{_site()}/verify?t={raw}"},
            related_type="proposal",
            related_id=str(proposal.id),
        )


async def issue_withdraw_token(db: AsyncSession, proposal: Proposal, call: CfpCall) -> str:
    """Replace any unused withdraw tokens with a fresh one; the caller commits."""
    await invalidate_tokens(db, target_id=proposal.id, purpose=TokenPurpose.withdraw_proposal)
    days = get_config().get("tokens.withdraw_default_days")
    return await issue_token(
        db,
        purpose=TokenPurpose.withdraw_proposal,
        target_id=proposal.id,
        email=proposal.email,
        expires_at=call.closes_at or _now() + timedelta(days=days),
    )


async def confirm_proposal(
    db: AsyncSession, sender: EmailSender, token: EmailToken, first_use: bool
) -> dict:
    proposal = await db.scalar(
        select(Proposal).where(Proposal.id == token.target_id).with_for_update()
    )
    if not first_use:
        if proposal is None or proposal.status == ProposalStatus.pending_verification:
            raise APIError(400, "TOKEN_INVALID", "This link isn't valid.")
        return {"kind": "proposal", "result": "already_confirmed"}
    if proposal is None:
        raise APIError(400, "TOKEN_INVALID", "This link isn't valid.")
    call = await db.get(CfpCall, proposal.cfp_call_id)
    if not cfp_is_open(call, _now()):
        await db.execute(delete(Proposal).where(Proposal.id == proposal.id))
        await db.commit()
        return {"kind": "proposal", "result": "closed"}
    proposal.status = ProposalStatus.submitted
    if proposal.announcements_opt_in_requested:
        await set_preference(db, proposal.email, via=ChangedVia.form, opt_in=True)
    raw = await issue_withdraw_token(db, proposal, call)
    await db.commit()
    await send_email(
        db,
        sender,
        to=proposal.email,
        template="proposal_received",
        context={
            "name": greeting_name(proposal.speaker_name),
            "proposal_title": proposal.title,
            "withdraw_link": f"{_site()}/withdraw?t={raw}",
        },
        related_type="proposal",
        related_id=str(proposal.id),
    )
    return {"kind": "proposal", "result": "confirmed"}


register_verifier(TokenPurpose.verify_proposal, confirm_proposal)


async def withdraw_proposal(db: AsyncSession, raw_token: str) -> dict:
    token, _ = await use_token(
        db, raw_token, purposes={TokenPurpose.withdraw_proposal}, consume=False
    )
    proposal = await db.scalar(
        select(Proposal).where(Proposal.id == token.target_id).with_for_update()
    )
    if proposal is None:
        raise APIError(400, "TOKEN_INVALID", "This link isn't valid.")
    if proposal.status == ProposalStatus.withdrawn:
        return {"result": "already_withdrawn"}
    call = await db.get(CfpCall, proposal.cfp_call_id)
    if (
        proposal.status not in WITHDRAWABLE
        or proposal.decision_notified_at is not None
        or not cfp_is_open(call, _now())
    ):
        raise APIError(
            409, "WITHDRAW_NOT_ALLOWED", "This proposal can no longer be withdrawn online."
        )
    proposal.status = ProposalStatus.withdrawn
    token.used_at = _now()
    await db.commit()
    return {"result": "withdrawn"}
