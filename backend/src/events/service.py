from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.events.models import Event, RegistrationState

IST = timezone(timedelta(hours=5, minutes=30), "IST")


def registration_status(event: Event, now: datetime, confirmed_count: int) -> RegistrationState:
    if not event.registration_enabled:
        return "closed"
    if event.registration_opens_at is not None and event.registration_opens_at > now:
        return "not_started"
    if now >= (event.registration_closes_at or event.starts_at):
        return "closed"
    if event.capacity is not None and confirmed_count >= event.capacity:
        return "full"
    return "open"


async def confirmed_count(db: AsyncSession, event_id: str) -> int:
    from src.registrations.models import Registration, RegistrationStatus

    return await db.scalar(
        select(func.count())
        .select_from(Registration)
        .where(Registration.event_id == event_id, Registration.status == RegistrationStatus.confirmed)
    )


async def get_event(db: AsyncSession, event_id: str) -> Event | None:
    return await db.get(Event, event_id)


def format_ist(dt: datetime) -> str:
    d = dt.astimezone(IST)
    hour = d.hour % 12 or 12
    return f"{d:%a}, {d.day} {d:%b} {d.year}, {hour}:{d:%M} {'AM' if d.hour < 12 else 'PM'} IST"
