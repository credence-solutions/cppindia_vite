import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.email.sender import MemoryEmailSender
from src.events.models import Event
from src.public.verify import _verifiers
from src.registrations.models import Registration, RegistrationStatus
from src.tokens.models import TokenPurpose
from src.tokens.service import issue_token, use_token


async def test_last_seat_two_confirms(real_sessionmaker):
    now = datetime.now(timezone.utc)
    async with real_sessionmaker() as s:
        s.add(Event(id="cap1", title="Cap", starts_at=now + timedelta(days=2),
                    ends_at=now + timedelta(days=2, hours=1), capacity=1))
        await s.flush()
        raws = []
        for i in range(2):
            reg = Registration(event_id="cap1", email=f"p{i}@example.com", name=f"P{i}",
                               status=RegistrationStatus.pending_verification)
            s.add(reg)
            await s.flush()
            raws.append(await issue_token(
                s, purpose=TokenPurpose.verify_registration, target_id=reg.id,
                email=reg.email, expires_at=now + timedelta(hours=1)))
        await s.commit()

    sender = MemoryEmailSender()

    async def confirm_in_own_session(raw):
        async with real_sessionmaker() as s:
            token, first = await use_token(s, raw, purposes={TokenPurpose.verify_registration})
            return await _verifiers[token.purpose](s, sender, token, first)

    results = await asyncio.gather(*(confirm_in_own_session(r) for r in raws))
    assert sorted(r["result"] for r in results) == ["confirmed", "full"]
    async with real_sessionmaker() as s:
        rows = (await s.scalars(select(Registration))).all()
        assert len(rows) == 1 and rows[0].status == RegistrationStatus.confirmed
    assert len(sender.outbox) == 1
