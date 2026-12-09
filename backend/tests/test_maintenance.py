import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from src import cli
from src.audit.models import AuditLog
from src.auth.models import StaffUser
from src.cfp.models import CfpCall, Proposal, ProposalFormat, ProposalLevel, ProposalNote, ProposalStatus
from src.email.models import ChangedVia, EmailLog, EmailPreference, EmailStatus
from src.email.sender import MemoryEmailSender
from src.events.models import Event
from src.maintenance import scheduler
from src.maintenance.retention import purge_old_registrations, purge_pending, run_daily
from src.registrations.models import Registration, RegistrationStatus
from src.settings import get_settings
from src.tokens.models import EmailToken, TokenPurpose

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def _event(id_="ev", ends=NOW + timedelta(days=30)):
    return Event(id=id_, title="T", starts_at=ends - timedelta(hours=1), ends_at=ends)


def _reg(event_id, email, status, age_h=0):
    return Registration(
        event_id=event_id, email=email, name="N", status=status,
        created_at=NOW - timedelta(hours=age_h),
    )


def _token(target_id, email, purpose=TokenPurpose.verify_registration):
    return EmailToken(
        token_hash=uuid.uuid4().hex, purpose=purpose, target_id=target_id, email=email,
        expires_at=NOW + timedelta(days=1),
    )


async def _count(db, model):
    return await db.scalar(select(func.count()).select_from(model))


async def test_purge_pending_only_old(db_session):
    db = db_session
    db.add(_event())
    await db.flush()
    young = _reg("ev", "a@x.in", RegistrationStatus.pending_verification, age_h=47)
    old = _reg("ev", "b@x.in", RegistrationStatus.pending_verification, age_h=49)
    confirmed = _reg("ev", "c@x.in", RegistrationStatus.confirmed, age_h=500)
    db.add_all([young, old, confirmed])
    call = CfpCall(slug="c", title="C")
    db.add(call)
    await db.flush()
    props = []
    for email, age in (("p1@x.in", 49), ("p2@x.in", 47)):
        p = Proposal(
            cfp_call_id=call.id, email=email, speaker_name="S", title="t", abstract="a",
            format=ProposalFormat.talk_30, level=ProposalLevel.beginner, bio="b",
            created_at=NOW - timedelta(hours=age),
        )
        props.append(p)
    db.add_all(props)
    await db.flush()
    db.add_all([_token(old.id, "b@x.in"), _token(young.id, "a@x.in"), _token(props[0].id, "p1@x.in")])
    await db.flush()

    assert await purge_pending(db, NOW) == 2
    regs = set((await db.scalars(select(Registration.email))).all())
    assert regs == {"a@x.in", "c@x.in"}
    assert set((await db.scalars(select(Proposal.email))).all()) == {"p2@x.in"}
    assert set((await db.scalars(select(EmailToken.target_id))).all()) == {young.id}


async def test_purge_old_registrations_keeps_count(db_session):
    db = db_session
    db.add_all([
        _event("old", NOW - timedelta(days=400)),
        _event("recent", NOW - timedelta(days=100)),
    ])
    await db.flush()
    r1 = _reg("old", "a@x.in", RegistrationStatus.confirmed)
    r2 = _reg("old", "b@x.in", RegistrationStatus.confirmed)
    r3 = _reg("old", "c@x.in", RegistrationStatus.cancelled)
    r4 = _reg("recent", "a@x.in", RegistrationStatus.confirmed)
    db.add_all([r1, r2, r3, r4])
    await db.flush()
    db.add_all([_token(r1.id, "a@x.in"), _token(r4.id, "a@x.in")])
    await db.flush()

    assert await purge_old_registrations(db, NOW) == 3
    assert (await db.get(Event, "old")).archived_confirmed_count == 2
    assert (await db.get(Event, "recent")).archived_confirmed_count is None
    assert await _count(db, Registration) == 1
    assert set((await db.scalars(select(EmailToken.target_id))).all()) == {r4.id}
    # a second run does not overwrite the archived count
    assert await purge_old_registrations(db, NOW) == 0
    assert (await db.get(Event, "old")).archived_confirmed_count == 2


async def test_run_daily_audits_counts(db_session):
    counts = await run_daily(db_session, NOW)
    assert counts == {"pending_purged": 0, "registrations_purged": 0}
    row = await db_session.scalar(select(AuditLog).where(AuditLog.action == "retention.run"))
    assert row.details == counts


@pytest.fixture
def _sender(monkeypatch):
    sender = MemoryEmailSender()
    monkeypatch.setattr(cli, "get_email_sender", lambda: sender)
    return sender


async def test_forget_removes_everything_and_audits_hash(real_sessionmaker, capsys):
    email = "Jane@X.in"
    norm = "jane@x.in"
    async with real_sessionmaker() as s:
        s.add(_event())
        call = CfpCall(slug="c", title="C")
        s.add(call)
        staff = StaffUser(email="m@x.in", name="M", role="moderator", is_active=True, totp_enabled=False)
        s.add(staff)
        await s.flush()
        reg = _reg("ev", norm, RegistrationStatus.confirmed)
        other = _reg("ev", "other@x.in", RegistrationStatus.confirmed)
        prop = Proposal(
            cfp_call_id=call.id, email=norm, speaker_name="S", title="t", abstract="a",
            format=ProposalFormat.talk_30, level=ProposalLevel.beginner, bio="b",
            status=ProposalStatus.submitted,
        )
        s.add_all([reg, other, prop])
        await s.flush()
        s.add_all([
            ProposalNote(proposal_id=prop.id, staff_user_id=staff.id, body="n"),
            _token(reg.id, norm), _token(other.id, "other@x.in"),
            EmailPreference(email=norm, changed_via=ChangedVia.form),
            EmailPreference(email="other@x.in", changed_via=ChangedVia.form),
            EmailLog(email=norm, template="t", status=EmailStatus.sent),
            EmailLog(email="other@x.in", template="t", status=EmailStatus.sent),
        ])
        await s.commit()

    # dry run: exit 1, nothing deleted
    assert await asyncio.to_thread(cli.main, ["forget", "--email", email]) == 1
    assert "Would delete" in capsys.readouterr().out
    async with real_sessionmaker() as s:
        assert await _count(s, Registration) == 2

    assert await asyncio.to_thread(cli.main, ["forget", "--email", email, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "registrations=1" in out and "proposals=1" in out
    async with real_sessionmaker() as s:
        assert [r.email for r in (await s.scalars(select(Registration))).all()] == ["other@x.in"]
        assert await _count(s, Proposal) == 0
        assert await _count(s, ProposalNote) == 0
        assert [t.email for t in (await s.scalars(select(EmailToken))).all()] == ["other@x.in"]
        assert [p.email for p in (await s.scalars(select(EmailPreference))).all()] == ["other@x.in"]
        assert [e.email for e in (await s.scalars(select(EmailLog))).all()] == ["other@x.in"]
        audit = await s.scalar(select(AuditLog).where(AuditLog.action == "data.forget"))
        assert audit.details["email_sha256"] == hashlib.sha256(norm.encode()).hexdigest()
        for row in (await s.scalars(select(AuditLog))).all():
            assert norm not in str(row.details) and email not in str(row.details)
            assert norm not in str(row.target_id)


def test_seed_dev_refuses_outside_dev(capsys):
    assert get_settings().environment == "test"
    assert cli.main(["seed-dev"]) == 1
    assert "dev" in capsys.readouterr().err


async def test_seed_dev_idempotent(real_sessionmaker, monkeypatch, capsys, _sender):
    monkeypatch.setattr(get_settings(), "environment", "dev")
    assert await asyncio.to_thread(cli.main, ["seed-dev"]) == 0
    first = capsys.readouterr().out
    assert "/dashboard/accept-invite?t=" in first and len(_sender.outbox) == 1
    assert await asyncio.to_thread(cli.main, ["seed-dev"]) == 0
    second = capsys.readouterr().out
    assert "already exists" in second and len(_sender.outbox) == 1
    async with real_sessionmaker() as s:
        ev = await s.get(Event, "talk-2027-01-14-mahendra-garodi")
        assert ev.capacity == 100 and ev.registration_enabled and ev.location_text == "Online"
        assert ev.starts_at == datetime(2027, 1, 14, 13, 30, tzinfo=timezone.utc)
        assert ev.ends_at == datetime(2027, 1, 14, 14, 30, tzinfo=timezone.utc)
        assert await _count(s, Event) == 1
        calls = (await s.scalars(select(CfpCall))).all()
        assert len(calls) == 1 and calls[0].slug == "tech-talks" and calls[0].max_per_email == 3
        assert calls[0].is_enabled and calls[0].closes_at is None
        assert await _count(s, StaffUser) == 1


async def test_scheduler_runs_immediately_repeats_and_cancels():
    calls = []

    async def fake():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")  # must be logged, not fatal

    task = scheduler.start_scheduler(interval_seconds=0.01, run=fake)
    await asyncio.sleep(0.1)
    assert len(calls) >= 2 and not task.done()
    await scheduler.stop_scheduler(task)
    assert task.cancelled() or task.done()
    n = len(calls)
    await asyncio.sleep(0.05)
    assert len(calls) == n


async def test_lifespan_runs_without_scheduler_in_test(monkeypatch):
    from src.main import app

    started = []
    monkeypatch.setattr("src.main.start_scheduler", lambda: started.append(1))
    async with app.router.lifespan_context(app):
        pass
    assert started == []


async def test_lifespan_does_not_wait_for_announcement_resume(monkeypatch):
    import time
    from types import SimpleNamespace

    from src.main import app

    resume_started = asyncio.Event()
    resume_cancelled = []

    async def slow_resume():
        resume_started.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            resume_cancelled.append(1)
            raise

    stopped = []

    async def fake_stop(task):
        stopped.append(task)

    monkeypatch.setattr("src.main.get_settings", lambda: SimpleNamespace(environment="dev"))
    monkeypatch.setattr("src.main.resume_announcements", slow_resume)
    monkeypatch.setattr("src.main.start_scheduler", lambda: "sched")
    monkeypatch.setattr("src.main.stop_scheduler", fake_stop)
    t0 = time.monotonic()
    async with app.router.lifespan_context(app):
        assert time.monotonic() - t0 < 1  # startup did not wait for the resume
        await asyncio.wait_for(resume_started.wait(), 1)  # ...but it is running
    assert resume_cancelled == [1] and stopped == ["sched"]
