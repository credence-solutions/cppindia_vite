import csv
import io
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from src.audit.models import AuditLog
from src.auth.permissions import Role
from src.email.models import EmailLog
from src.events.models import Event
from src.registrations.models import ExperienceLevel, Registration, RegistrationStatus

A = "/api/v1/admin"
START = datetime(2027, 1, 14, 13, 30, tzinfo=timezone.utc)


def _body(**over):
    base = {
        "title": "Ranges Deep Dive",
        "starts_at": "2027-01-14T13:30:00Z",
        "ends_at": "2027-01-14T15:00:00Z",
        "registration_enabled": True,
        "location_text": "Online",
    }
    base.update(over)
    return base


async def make_event(db, id_="ev-one", **over):
    base = dict(
        id=id_, title="Ranges Deep Dive", starts_at=START, ends_at=START + timedelta(hours=1, minutes=30),
        location_text="Online", registration_enabled=True,
    )
    base.update(over)
    e = Event(**base)
    db.add(e)
    await db.flush()
    return e


async def make_reg(db, ev, email, status=RegistrationStatus.confirmed, **over):
    base = dict(
        event_id=ev.id, email=email, name="Asha Rao", organisation="Acme",
        experience_level=ExperienceLevel.intermediate, heard_from="Friend", status=status,
    )
    base.update(over)
    r = Registration(**base)
    db.add(r)
    await db.flush()
    return r


async def test_moderator_sees_names_not_emails(staff_client, db_session):
    ev = await make_event(db_session)
    await make_reg(db_session, ev, "asha@example.com")
    await make_reg(db_session, ev, "pending@example.com", RegistrationStatus.pending_verification, name="Pen Ding")
    mod = await staff_client(Role.moderator)
    r = await mod.get(f"{A}/events/{ev.id}/registrations")
    assert r.status_code == 200
    rows = r.json()
    assert {x["name"] for x in rows} == {"Asha Rao", "Pen Ding"}
    assert set(rows[0]) == {"name", "organisation", "experience_level", "status", "created_at"}
    assert "@" not in r.text
    assert (await mod.get(f"{A}/events/{ev.id}/registrations.csv")).status_code == 403


async def test_events_list_counts_and_is_past(staff_client, db_session):
    ev = await make_event(db_session)
    await make_reg(db_session, ev, "a@example.com")
    await make_reg(db_session, ev, "b@example.com")
    await make_reg(db_session, ev, "c@example.com", RegistrationStatus.pending_verification)
    await make_reg(db_session, ev, "d@example.com", RegistrationStatus.cancelled)
    old = await make_event(
        db_session, "ev-old", starts_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        ends_at=datetime(2020, 1, 1, 2, tzinfo=timezone.utc),
    )
    mod = await staff_client(Role.moderator)
    rows = (await mod.get(f"{A}/events")).json()
    assert [x["id"] for x in rows] == ["ev-one", "ev-old"]
    assert rows[0]["counts"] == {"confirmed": 2, "pending": 1, "cancelled": 1}
    assert rows[1]["counts"] == {"confirmed": 0, "pending": 0, "cancelled": 0}
    assert rows[0]["is_past"] is False and rows[1]["is_past"] is True
    assert {"id", "title", "starts_at", "registration_enabled", "capacity"} <= set(rows[0])
    assert old.id == "ev-old"


async def test_upsert_creates_and_audits(staff_client, db_session):
    admin = await staff_client(Role.admin)
    r = await admin.put(f"{A}/events/new-event", json=_body(capacity=50))
    assert r.status_code == 200
    out = r.json()
    assert out["time_changed"] is False and out["confirmed_count"] == 0
    assert out["event"]["id"] == "new-event" and out["event"]["capacity"] == 50
    assert (await db_session.get(Event, "new-event")).title == "Ranges Deep Dive"
    acts = [a.action for a in (await db_session.scalars(select(AuditLog))).all()]
    assert "event.upsert" in acts
    mod = await staff_client(Role.moderator)
    assert (await mod.put(f"{A}/events/new-event", json=_body())).status_code == 403


@pytest.mark.parametrize(
    "path,body,field",
    [
        ("Bad_Id", _body(), None),
        ("ok-id", _body(ends_at="2027-01-14T13:30:00Z"), "ends_at"),
        ("ok-id", _body(starts_at="2027-01-14T13:30:00"), "starts_at"),
        ("ok-id", _body(capacity=0), "capacity"),
        ("ok-id", _body(title=""), "title"),
        ("ok-id", _body(location_text="x" * 121), "location_text"),
    ],
)
async def test_upsert_validation(staff_client, path, body, field):
    admin = await staff_client(Role.admin)
    r = await admin.put(f"{A}/events/{path}", json=body)
    assert r.status_code in (404, 422)
    if field:
        assert field in r.json()["error"]["fields"]


async def test_join_url_allowlist(staff_client):
    admin = await staff_client(Role.admin)
    r = await admin.put(f"{A}/events/ev-join", json=_body(join_url="https://evil.example/x"))
    assert r.status_code == 422 and "join_url" in r.json()["error"]["fields"]
    r = await admin.put(f"{A}/events/ev-join", json=_body(join_url="https://zoom.us/j/1"))
    assert r.status_code == 200 and r.json()["event"]["join_url"] == "https://zoom.us/j/1"


async def test_time_changed_flag(staff_client, db_session):
    ev = await make_event(db_session)
    await make_reg(db_session, ev, "a@example.com")
    admin = await staff_client(Role.admin)
    r = await admin.put(f"{A}/events/{ev.id}", json=_body())
    assert r.json()["time_changed"] is False and r.json()["confirmed_count"] == 1
    r = await admin.put(f"{A}/events/{ev.id}", json=_body(title="Renamed", location_text="Pune"))
    assert r.json()["time_changed"] is False
    r = await admin.put(f"{A}/events/{ev.id}", json=_body(starts_at="2027-01-15T13:30:00Z", ends_at="2027-01-15T15:00:00Z"))
    assert r.json()["time_changed"] is True
    r = await admin.put(f"{A}/events/{ev.id}", json=_body(starts_at="2027-01-15T13:30:00Z", ends_at="2027-01-15T16:00:00Z"))
    assert r.json()["time_changed"] is True


async def test_registration_only_change_is_not_time_change(staff_client, db_session):
    ev = await make_event(db_session)
    admin = await staff_client(Role.admin)
    r = await admin.put(
        f"{A}/events/{ev.id}",
        json=_body(registration_opens_at="2027-01-01T00:00:00Z", registration_closes_at="2027-01-10T00:00:00Z", capacity=10),
    )
    assert r.status_code == 200 and r.json()["time_changed"] is False


async def test_csv_escapes_formulas_and_is_audited(staff_client, db_session):
    ev = await make_event(db_session)
    await make_reg(db_session, ev, "a@example.com", organisation='=HYPERLINK("x")', name="+cmd")
    await make_reg(db_session, ev, "b@example.com", RegistrationStatus.cancelled, heard_from="@x")
    await make_reg(db_session, ev, "c@example.com", RegistrationStatus.pending_verification)
    admin = await staff_client(Role.admin)
    r = await admin.get(f"{A}/events/{ev.id}/registrations.csv")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == 'attachment; filename="ev-one-registrations.csv"'
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["name", "email", "organisation", "experience_level", "heard_from", "status", "registered_at"]
    assert len(rows) == 3  # pending excluded
    by_email = {x[1]: x for x in rows[1:]}
    assert by_email["a@example.com"][0] == "'+cmd"
    assert by_email["a@example.com"][2].startswith("'=")
    assert by_email["b@example.com"][4] == "'@x" and by_email["b@example.com"][5] == "cancelled"
    assert by_email["a@example.com"][6].endswith("+00:00") or by_email["a@example.com"][6].endswith("Z")
    log = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "registration.export"))).one()
    assert log.details["rows"] == 2


async def test_reminder_requires_matching_count(staff_client, db_session, outbox):
    ev = await make_event(db_session)
    await make_reg(db_session, ev, "a@example.com")
    admin = await staff_client(Role.admin)
    r = await admin.post(f"{A}/events/{ev.id}/reminder", json={"expected_recipients": 5})
    assert r.status_code == 409 and r.json()["error"]["code"] == "RECIPIENTS_CHANGED"
    r = await admin.post(f"{A}/events/{ev.id}/notify-change", json={"kind": "updated", "expected_recipients": 0})
    assert r.status_code == 409
    r = await admin.post(f"{A}/events/{ev.id}/notify-change", json={"kind": "bogus", "expected_recipients": 1})
    assert r.status_code == 422
    assert (await admin.post(f"{A}/events/nope-x/reminder", json={"expected_recipients": 0})).status_code == 404
    assert outbox.outbox == []


@pytest.fixture
def shared_session(db_session, monkeypatch):
    """Make the background job's own `SessionLocal()` hand out the test's savepoint session."""
    from src.events import router_admin

    class _Ctx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(router_admin, "SessionLocal", lambda: _Ctx())


async def test_reminder_sends_to_confirmed_only(staff_client, db_session, outbox, shared_session):
    ev = await make_event(db_session, join_url="https://zoom.us/j/9")
    await make_reg(db_session, ev, "a@example.com", name="Asha Rao")
    await make_reg(db_session, ev, "b@example.com", name="Bo http://spam.com")
    await make_reg(db_session, ev, "pend@example.com", RegistrationStatus.pending_verification)
    await make_reg(db_session, ev, "canc@example.com", RegistrationStatus.cancelled)
    admin = await staff_client(Role.admin)
    r = await admin.post(f"{A}/events/{ev.id}/reminder", json={"expected_recipients": 2})
    assert r.status_code == 202 and r.json() == {"recipients": 2}
    assert sorted(m.to for m in outbox.outbox) == ["a@example.com", "b@example.com"]
    m = next(m for m in outbox.outbox if m.to == "a@example.com")
    assert m.subject == "Reminder: Ranges Deep Dive"
    assert "https://zoom.us/j/9" in m.text and "/cancel?t=" in m.text and "Asha Rao" in m.text
    assert "IST" in m.text
    b = next(m for m in outbox.outbox if m.to == "b@example.com")
    assert "spam.com" not in b.text
    logs = (await db_session.scalars(select(EmailLog).where(EmailLog.template == "event_reminder"))).all()
    assert all(lg.related_type == "registration" and lg.related_id for lg in logs) and len(logs) == 2
    assert "event.reminder" in [a.action for a in (await db_session.scalars(select(AuditLog))).all()]


async def test_notify_updated(staff_client, db_session, outbox, shared_session):
    ev = await make_event(db_session, location_text="Pune")
    await make_reg(db_session, ev, "a@example.com")
    admin = await staff_client(Role.admin)
    r = await admin.post(f"{A}/events/{ev.id}/notify-change", json={"kind": "updated", "expected_recipients": 1})
    assert r.status_code == 202
    m = outbox.outbox[0]
    assert m.subject == "Updated: Ranges Deep Dive" and "Pune" in m.text and "/cancel?t=" in m.text
    assert "event.notify_change" in [a.action for a in (await db_session.scalars(select(AuditLog))).all()]


async def test_cancelled_notice_template(staff_client, db_session, outbox, shared_session):
    ev = await make_event(db_session)
    await make_reg(db_session, ev, "a@example.com")
    admin = await staff_client(Role.admin)
    r = await admin.post(f"{A}/events/{ev.id}/notify-change", json={"kind": "cancelled", "expected_recipients": 1})
    assert r.status_code == 202
    m = outbox.outbox[0]
    assert m.subject == "Cancelled: Ranges Deep Dive"
    assert "cancel?t=" not in m.text and "cancel?t=" not in m.html


async def test_job_uses_its_own_session(real_sessionmaker, outbox):
    """The background job opens a fresh session, so it only sees committed data."""
    from src.events.router_admin import send_event_notices

    async with real_sessionmaker() as s:
        ev = await make_event(s)
        await make_reg(s, ev, "a@example.com")
        await make_reg(s, ev, "x@example.com", RegistrationStatus.cancelled)
        await s.commit()
    await send_event_notices("reminder", "ev-one", outbox, real_sessionmaker)
    assert [m.to for m in outbox.outbox] == ["a@example.com"]


async def test_resend_registration_confirmed(staff_client, db_session, outbox):
    from src.email.models import EmailStatus

    ev = await make_event(db_session)
    reg = await make_reg(db_session, ev, "a@example.com")
    log = EmailLog(
        email=reg.email, template="registration_confirmed", related_type="registration",
        related_id=str(reg.id), status=EmailStatus.failed,
    )
    db_session.add(log)
    await db_session.flush()
    admin = await staff_client(Role.admin)
    r = await admin.post(f"{A}/email-log/{log.id}/resend")
    assert r.status_code == 200 and r.json()["status"] == "sent"
    m = outbox.outbox[0]
    assert "/cancel?t=" in m.text and m.attachments and m.attachments[0].filename.endswith(".ics")


async def test_resend_reminder_only_if_confirmed(staff_client, db_session, outbox):
    from src.email.models import EmailStatus

    ev = await make_event(db_session)
    ok = await make_reg(db_session, ev, "a@example.com")
    gone = await make_reg(db_session, ev, "b@example.com", RegistrationStatus.cancelled)
    admin = await staff_client(Role.admin)
    logs = []
    for reg in (ok, gone):
        lg = EmailLog(
            email=reg.email, template="event_reminder", related_type="registration",
            related_id=str(reg.id), status=EmailStatus.failed,
        )
        db_session.add(lg)
        logs.append(lg)
    await db_session.flush()
    r = await admin.post(f"{A}/email-log/{logs[0].id}/resend")
    assert r.status_code == 200 and outbox.outbox[0].subject.startswith("Reminder:")
    r = await admin.post(f"{A}/email-log/{logs[1].id}/resend")
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_RESENDABLE"


async def test_cancelled_notice_closes_registration(staff_client, db_session, outbox, shared_session):
    from tests.test_registration_public import reg_payload, reg_url

    ev = await make_event(db_session, starts_at=datetime(2099, 1, 1, tzinfo=timezone.utc), ends_at=datetime(2099, 1, 1, 2, tzinfo=timezone.utc))
    await make_reg(db_session, ev, "a@example.com")
    admin = await staff_client(Role.admin)
    pub = "/api/v1/public"
    assert (await admin.get(f"{pub}/events/{ev.id}/registration")).json()["status"] == "open"

    r = await admin.post(f"{A}/events/{ev.id}/notify-change", json={"kind": "updated", "expected_recipients": 1})
    assert r.status_code == 202
    assert (await admin.get(f"{pub}/events/{ev.id}/registration")).json()["status"] == "open"

    r = await admin.post(f"{A}/events/{ev.id}/notify-change", json={"kind": "cancelled", "expected_recipients": 1})
    assert r.status_code == 202
    assert (await admin.get(f"{pub}/events/{ev.id}/registration")).json()["status"] == "closed"
    r = await admin.post(reg_url(ev), json=reg_payload(email="new@example.com"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "REGISTRATION_NOT_OPEN"
    audits = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "event.notify_change"))).all()
    assert any(a.details.get("registration_disabled") is True for a in audits)


async def test_get_event_detail_returns_settings(staff_client, db_session):
    ev = await make_event(db_session, join_url=None)
    mod = await staff_client(Role.moderator)
    r = await mod.get(f"{A}/events/{ev.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == ev.id and body["location_text"] == "Online" and "ends_at" in body
    assert (await mod.get(f"{A}/events/nope-nope")).status_code == 404
