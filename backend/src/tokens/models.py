import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.common.models import Base, TimestampMixin, UUIDPKMixin


class TokenPurpose(StrEnum):
    verify_registration = "verify_registration"
    verify_proposal = "verify_proposal"
    cancel_registration = "cancel_registration"
    withdraw_proposal = "withdraw_proposal"
    staff_invite = "staff_invite"
    password_reset = "password_reset"


class EmailToken(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "email_tokens"
    __table_args__ = (Index("ix_email_tokens_target_id_purpose", "target_id", "purpose"),)

    token_hash: Mapped[str] = mapped_column(Text, unique=True)
    purpose: Mapped[TokenPurpose] = mapped_column(Enum(TokenPurpose, name="token_purpose"))
    target_id: Mapped[uuid.UUID]
    email: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
