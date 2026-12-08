from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column
import uuid

from src.common.models import Base, TimestampMixin, UUIDPKMixin


class SuppressedReason(StrEnum):
    bounce = "bounce"
    complaint = "complaint"
    manual = "manual"


class ChangedVia(StrEnum):
    form = "form"
    unsubscribe_link = "unsubscribe_link"
    one_click = "one_click"
    admin = "admin"
    provider_webhook = "provider_webhook"


class EmailStatus(StrEnum):
    queued = "queued"
    sent = "sent"
    failed = "failed"
    skipped_preference = "skipped_preference"
    skipped_suppressed = "skipped_suppressed"


class EmailPreference(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "email_preferences"

    email: Mapped[str] = mapped_column(Text, unique=True)
    announcements_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False)
    suppressed_reason: Mapped[SuppressedReason | None] = mapped_column(
        Enum(SuppressedReason, name="suppressed_reason"), nullable=True
    )
    changed_via: Mapped[ChangedVia] = mapped_column(Enum(ChangedVia, name="changed_via"))
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class EmailLog(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "email_log"
    __table_args__ = (
        Index("ix_email_log_related", "related_type", "related_id"),
        Index("ix_email_log_announcement_id", "announcement_id"),
    )

    email: Mapped[str] = mapped_column(Text)
    template: Mapped[str] = mapped_column(Text)
    related_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    related_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[EmailStatus] = mapped_column(Enum(EmailStatus, name="email_status"))
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    announcement_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("announcements.id", ondelete="SET NULL", name="fk_email_log_announcement_id"), nullable=True
    )
from src.announcements import models as _announcements_models  # noqa: E402,F401  (FK target of email_log)
