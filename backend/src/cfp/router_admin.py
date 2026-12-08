import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.service import record_audit
from src.auth.dependencies import CurrentStaff, require_permission
from src.auth.models import StaffUser
from src.cfp.models import CfpCall, Proposal, ProposalNote, ProposalStatus
from src.cfp.service import _site, issue_withdraw_token
from src.common.errors import APIError
from src.common.request import client_ip
from src.common.text import greeting_name
from src.database import get_db
from src.email.models import EmailLog
from src.email.resend import register_resender
from src.email.sender import EmailSender, get_email_sender
from src.email.service import send_email

router = APIRouter(prefix="/api/v1/admin", tags=["admin-cfp"])

SLUG_PATTERN = r"^[a-z0-9-]{3,60}$"
DECISION_TEMPLATES = {
    ProposalStatus.accepted: "proposal_accepted",
    ProposalStatus.rejected: "proposal_rejected",
}


def _utc(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)
    return v


class CfpCreate(BaseModel):
    slug: str = Field(pattern=SLUG_PATTERN)
    title: str = Field(min_length=1, max_length=150)
    opens_at: datetime | None = None
    closes_at: datetime | None = None
    is_enabled: bool = True
    max_per_email: int = Field(default=3, ge=1, le=10)


class CfpPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=150)
    opens_at: datetime | None = None
    closes_at: datetime | None = None
    is_enabled: bool | None = None
    max_per_email: int | None = Field(default=None, ge=1, le=10)


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class DecisionIn(BaseModel):
    status: Literal["submitted", "accepted", "rejected", "maybe"]


class NotifyIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


def _call_payload(c: CfpCall) -> dict:
    return {
        "id": str(c.id),
        "slug": c.slug,
        "title": c.title,
        "opens_at": c.opens_at,
        "closes_at": c.closes_at,
        "is_enabled": c.is_enabled,
        "max_per_email": c.max_per_email,
        "created_at": c.created_at,
    }


def _check_window(opens_at: datetime | None, closes_at: datetime | None) -> None:
    if opens_at and closes_at and closes_at <= opens_at:
        raise APIError(
            422, "VALIDATION_ERROR", "Invalid request",
            {"closes_at": "Closing time must be after the opening time."},
        )


@router.get("/cfp")
async def list_calls(
    _: CurrentStaff = Depends(require_permission("cfp.manage")), db: AsyncSession = Depends(get_db)
):
    rows = await db.scalars(select(CfpCall).order_by(CfpCall.created_at.desc(), CfpCall.id))
    return [_call_payload(c) for c in rows]


@router.post("/cfp", status_code=201)
async def create_call(
    body: CfpCreate,
    request: Request,
    staff: CurrentStaff = Depends(require_permission("cfp.manage")),
    db: AsyncSession = Depends(get_db),
):
    opens_at, closes_at = _utc(body.opens_at), _utc(body.closes_at)
    _check_window(opens_at, closes_at)
    if await db.scalar(select(CfpCall.id).where(CfpCall.slug == body.slug)):
        raise APIError(409, "CFP_EXISTS", "A call with this slug already exists.")
    call = CfpCall(
        slug=body.slug, title=body.title, opens_at=opens_at, closes_at=closes_at,
        is_enabled=body.is_enabled, max_per_email=body.max_per_email,
    )
    db.add(call)
    await db.flush()
    await record_audit(
        db, action="cfp.create", staff_user_id=staff.id, target_type="cfp_call",
        target_id=str(call.id), details={"slug": call.slug}, ip=client_ip(request),
    )
    await db.commit()
    return _call_payload(call)


@router.patch("/cfp/{slug}")
async def update_call(
    slug: str,
    body: CfpPatch,
    request: Request,
    staff: CurrentStaff = Depends(require_permission("cfp.manage")),
    db: AsyncSession = Depends(get_db),
):
    call = await db.scalar(select(CfpCall).where(CfpCall.slug == slug).with_for_update())
    if call is None:
        raise APIError(404, "CFP_NOT_FOUND", "Call for speakers not found.")
    changes = {k: getattr(body, k) for k in body.model_fields_set}
    for key in ("title", "is_enabled", "max_per_email"):
        if key in changes and changes[key] is None:
            raise APIError(422, "VALIDATION_ERROR", "Invalid request", {key: "This field cannot be empty."})
    for key in ("opens_at", "closes_at"):
        if key in changes:
            changes[key] = _utc(changes[key])
    _check_window(changes.get("opens_at", call.opens_at), changes.get("closes_at", call.closes_at))
    for key, value in changes.items():
        setattr(call, key, value)
    await record_audit(
        db, action="cfp.update", staff_user_id=staff.id, target_type="cfp_call",
        target_id=str(call.id), details={"slug": call.slug, "fields": sorted(changes)},
        ip=client_ip(request),
    )
    await db.commit()
    return _call_payload(call)


@router.get("/proposals")
async def list_proposals(
    cfp: str | None = None,
    status: str | None = None,
    _: CurrentStaff = Depends(require_permission("proposal.view")),
    db: AsyncSession = Depends(get_db),
):
    status_filter: ProposalStatus | None = None
    if status is not None:
        try:
            status_filter = ProposalStatus(status)
        except ValueError:
            raise APIError(422, "VALIDATION_ERROR", "Invalid request", {"status": "Unknown status."})
    notes_count = (
        select(func.count(ProposalNote.id))
        .where(ProposalNote.proposal_id == Proposal.id)
        .correlate(Proposal)
        .scalar_subquery()
    )
    q = (
        select(Proposal, CfpCall.slug, notes_count)
        .join(CfpCall, CfpCall.id == Proposal.cfp_call_id)
        .where(Proposal.status != ProposalStatus.pending_verification)
        .order_by(Proposal.created_at.desc(), Proposal.id)
    )
    if cfp:
        q = q.where(CfpCall.slug == cfp)
    if status_filter:
        q = q.where(Proposal.status == status_filter)
    return [
        {
            "id": str(p.id),
            "cfp_slug": slug,
            "title": p.title,
            "speaker_name": p.speaker_name,
            "format": p.format.value,
            "level": p.level.value,
            "topics": p.topics,
            "status": p.status.value,
            "notes_count": count,
            "created_at": p.created_at,
            "decision_notified_at": p.decision_notified_at,
        }
        for p, slug, count in (await db.execute(q)).all()
    ]


async def _get_visible(db: AsyncSession, proposal_id: uuid.UUID, *, lock: bool = False) -> Proposal:
    q = select(Proposal).where(
        Proposal.id == proposal_id, Proposal.status != ProposalStatus.pending_verification
    )
    if lock:
        q = q.with_for_update()
    proposal = await db.scalar(q)
    if proposal is None:
        raise APIError(404, "NOT_FOUND", "Proposal not found.")
    return proposal


async def _notes(db: AsyncSession, proposal_id: uuid.UUID) -> list[dict]:
    rows = await db.execute(
        select(ProposalNote, StaffUser.name)
        .join(StaffUser, StaffUser.id == ProposalNote.staff_user_id)
        .where(ProposalNote.proposal_id == proposal_id)
        .order_by(ProposalNote.created_at, ProposalNote.id)
    )
    return [{"author_name": name, "body": n.body, "created_at": n.created_at} for n, name in rows.all()]


@router.get("/proposals/{proposal_id}")
async def proposal_detail(
    proposal_id: uuid.UUID,
    staff: CurrentStaff = Depends(require_permission("proposal.view")),
    db: AsyncSession = Depends(get_db),
):
    p = await _get_visible(db, proposal_id)
    call = await db.get(CfpCall, p.cfp_call_id)
    out = {
        "id": str(p.id),
        "cfp_slug": call.slug,
        "title": p.title,
        "speaker_name": p.speaker_name,
        "abstract": p.abstract,
        "format": p.format.value,
        "level": p.level.value,
        "bio": p.bio,
        "co_speakers": p.co_speakers,
        "previous_talks_url": p.previous_talks_url,
        "topics": p.topics,
        "status": p.status.value,
        "recording_consent": p.recording_consent,
        "created_at": p.created_at,
        "decision_notified_at": p.decision_notified_at,
        "notes": await _notes(db, p.id),
    }
    if "proposal.view_contact" in staff.permissions:
        out["email"] = p.email
    return out


@router.post("/proposals/{proposal_id}/notes", status_code=201)
async def add_note(
    proposal_id: uuid.UUID,
    body: NoteIn,
    staff: CurrentStaff = Depends(require_permission("proposal.note")),
    db: AsyncSession = Depends(get_db),
):
    p = await _get_visible(db, proposal_id)
    note = ProposalNote(proposal_id=p.id, staff_user_id=staff.id, body=body.body)
    db.add(note)
    await db.commit()
    return {"author_name": staff.name, "body": note.body, "created_at": note.created_at}


@router.patch("/proposals/{proposal_id}")
async def decide(
    proposal_id: uuid.UUID,
    body: DecisionIn,
    request: Request,
    staff: CurrentStaff = Depends(require_permission("proposal.decide")),
    db: AsyncSession = Depends(get_db),
):
    p = await db.scalar(select(Proposal).where(Proposal.id == proposal_id).with_for_update())
    if p is None:
        raise APIError(404, "NOT_FOUND", "Proposal not found.")
    if p.status in (ProposalStatus.pending_verification, ProposalStatus.withdrawn):
        raise APIError(409, "NOT_DECIDABLE", "This proposal can't be decided.")
    if p.decision_notified_at is not None:
        raise APIError(409, "DECISION_ALREADY_SENT", "The decision email was already sent.")
    old = p.status
    p.status = ProposalStatus(body.status)
    await record_audit(
        db, action="proposal.decide", staff_user_id=staff.id, target_type="proposal",
        target_id=str(p.id), details={"from": old.value, "to": p.status.value}, ip=client_ip(request),
    )
    await db.commit()
    return {"id": str(p.id), "status": p.status.value}


async def _send_decision(db: AsyncSession, sender: EmailSender, p: Proposal) -> EmailLog:
    return await send_email(
        db, sender, to=p.email, template=DECISION_TEMPLATES[p.status],
        context={"name": greeting_name(p.speaker_name), "proposal_title": p.title},
        related_type="proposal", related_id=str(p.id),
    )


@router.post("/proposals/notify")
async def notify(
    body: NotifyIn,
    request: Request,
    staff: CurrentStaff = Depends(require_permission("proposal.notify")),
    db: AsyncSession = Depends(get_db),
    sender: EmailSender = Depends(get_email_sender),
):
    ids = list(dict.fromkeys(body.ids))
    rows = (
        await db.scalars(
            select(Proposal)
            .where(
                Proposal.id.in_(ids),
                Proposal.status.in_(list(DECISION_TEMPLATES)),
                Proposal.decision_notified_at.is_(None),
            )
            .with_for_update()
        )
    ).all()
    eligible = {p.id: p for p in rows}
    now = datetime.now(timezone.utc)
    for p in rows:
        p.decision_notified_at = now
    sent = [str(i) for i in ids if i in eligible]
    skipped = [str(i) for i in ids if i not in eligible]
    await record_audit(
        db, action="proposal.notify", staff_user_id=staff.id, target_type="proposal",
        details={"sent": sent, "skipped": skipped}, ip=client_ip(request),
    )
    await db.commit()
    for i in ids:
        if i in eligible:
            await _send_decision(db, sender, eligible[i])
    return {"sent": sent, "skipped": skipped}


# --- resenders (used by POST /email-log/{id}/resend) ---


async def _load_for_resend(db: AsyncSession, related_id: str) -> Proposal:
    try:
        pid = uuid.UUID(related_id)
    except ValueError:
        raise APIError(404, "NOT_FOUND", "Proposal not found.")
    p = await db.get(Proposal, pid)
    if p is None:
        raise APIError(404, "NOT_FOUND", "Proposal not found.")
    return p


async def resend_proposal_received(db: AsyncSession, sender: EmailSender, related_id: str) -> EmailLog:
    p = await _load_for_resend(db, related_id)
    if p.status in (ProposalStatus.pending_verification, ProposalStatus.withdrawn):
        raise APIError(409, "NOT_RESENDABLE", "This proposal can't receive that email.")
    call = await db.get(CfpCall, p.cfp_call_id)
    raw = await issue_withdraw_token(db, p, call)
    await db.commit()
    return await send_email(
        db, sender, to=p.email, template="proposal_received",
        context={
            "name": greeting_name(p.speaker_name),
            "proposal_title": p.title,
            "withdraw_link": f"{_site()}/withdraw?t={raw}",
        },
        related_type="proposal", related_id=str(p.id),
    )


def _decision_resender(status: ProposalStatus):
    async def resend(db: AsyncSession, sender: EmailSender, related_id: str) -> EmailLog:
        p = await _load_for_resend(db, related_id)
        if p.status != status:
            raise APIError(409, "NOT_RESENDABLE", "The proposal's decision has changed.")
        return await _send_decision(db, sender, p)

    return resend


register_resender("proposal_received", "proposal", "proposal.notify", resend_proposal_received)
for _status, _template in DECISION_TEMPLATES.items():
    register_resender(_template, "proposal", "proposal.notify", _decision_resender(_status))
