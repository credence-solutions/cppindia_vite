import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from src.common.models import Base, TimestampMixin, UUIDPKMixin


class ExperienceLevel(StrEnum):
    student = "student"
    beginner = "beginner"
    intermediate = "intermediate"
    advanced = "advanced"


class RegistrationStatus(StrEnum):
    pending_verification = "pending_verification"
    confirmed = "confirmed"
    cancelled = "cancelled"


class Registration(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "registrations"
    __table_args__ = (
        Index(
            "uq_registration_event_email",
            "event_id",
            "email",
            unique=True,
            postgresql_where=text("status <> 'cancelled'"),
        ),
    )

    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    organisation: Mapped[str | None] = mapped_column(Text, nullable=True)
    experience_level: Mapped[ExperienceLevel | None] = mapped_column(
        Enum(ExperienceLevel, name="experience_level"), nullable=True
    )
    heard_from: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[RegistrationStatus] = mapped_column(
        Enum(RegistrationStatus, name="registration_status"),
        default=RegistrationStatus.pending_verification,
    )
    coc_accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    recording_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    announcements_opt_in_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submit_ip: Mapped[str | None] = mapped_column(INET, nullable=True)
