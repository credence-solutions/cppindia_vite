from datetime import datetime
from typing import Literal

from sqlalchemy import Boolean, DateTime, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.common.models import Base, TimestampMixin


class Event(TimestampMixin, Base):
    """Registration settings for an event; `id` matches the event's id in events.json."""

    __tablename__ = "events"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    registration_opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    registration_closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    registration_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    join_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    location_text: Mapped[str] = mapped_column(Text, default="Online", server_default="Online")
    archived_confirmed_count: Mapped[int | None] = mapped_column(Integer, nullable=True)


RegistrationState = Literal["open", "closed", "full", "not_started"]
