import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import ARRAY, Boolean, DateTime, Enum, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from src.common.models import Base, TimestampMixin, UUIDPKMixin


class ProposalFormat(StrEnum):
    talk_60 = "talk_60"
    talk_30 = "talk_30"
    lightning = "lightning"
    workshop = "workshop"


class ProposalLevel(StrEnum):
    beginner = "beginner"
    intermediate = "intermediate"
    advanced = "advanced"


class ProposalStatus(StrEnum):
    pending_verification = "pending_verification"
    submitted = "submitted"
    accepted = "accepted"
    rejected = "rejected"
    maybe = "maybe"
    withdrawn = "withdrawn"


class CfpCall(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "cfp_calls"

    slug: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    max_per_email: Mapped[int] = mapped_column(Integer, default=3, server_default="3")


class Proposal(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "proposals"
    __table_args__ = (Index("ix_proposals_cfp_call_id_email", "cfp_call_id", "email"),)

    cfp_call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cfp_calls.id"))
    email: Mapped[str] = mapped_column(Text)
    speaker_name: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    abstract: Mapped[str] = mapped_column(Text)
    format: Mapped[ProposalFormat] = mapped_column(Enum(ProposalFormat, name="proposal_format"))
    level: Mapped[ProposalLevel] = mapped_column(Enum(ProposalLevel, name="proposal_level"))
    bio: Mapped[str] = mapped_column(Text)
    co_speakers: Mapped[str | None] = mapped_column(Text, nullable=True)
    previous_talks_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    topics: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    status: Mapped[ProposalStatus] = mapped_column(
        Enum(ProposalStatus, name="proposal_status"), default=ProposalStatus.pending_verification
    )
    decision_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    coc_accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    recording_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    announcements_opt_in_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    submit_ip: Mapped[str | None] = mapped_column(INET, nullable=True)


class ProposalNote(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "proposal_notes"

    proposal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("proposals.id", ondelete="CASCADE"))
    staff_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id"))
    body: Mapped[str] = mapped_column(Text)


def cfp_is_open(call: CfpCall, now: datetime) -> bool:
    return (
        call.is_enabled
        and (call.opens_at is None or call.opens_at <= now)
        and (call.closes_at is None or call.closes_at > now)
    )
