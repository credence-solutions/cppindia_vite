import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from src.email.models import EmailPreference
from src.events.models import Event
from src.events.service import registration_status
from src.registrations.models import Registration, RegistrationStatus

API = "/api/v1/public"


def _now():
    return datetime.now(timezone.utc)


def _event(id_="ev-open", **over):
    base = dict(
        id=id_,
        title="Ranges Deep Dive",
        starts_at=datetime(2027, 1, 14, 13, 30, tzinfo=timezone.utc),
        ends_at=datetime(2027, 1, 14, 15, 0, tzinfo=timezone.utc),
        location_text="Online",
        registration_enabled=True,
    )
    base.update(over)
    return Event(**base)


@pytest.fixture
async def open_event(db_session):
    e = _event()
    db_session.add(e)
    await db_session.flush()
    return e


def reg_payload(**over):
    base = {
        "name": "Asha Rao",
        "email": "asha@example.com",
        "organisation": "Acme",
        "experience_level": "intermediate",
        "heard_from": "Friend",
        "coc_accepted": True,
        "recording_consent": True,
        "announcements_opt_in": False,
        "website": "",
        "form_elapsed_ms": 10_000,
    }
    base.update(over)
    return base


def reg_url(ev):
    return f"{API}/events/{ev.id}/registrations"


def link_token(text):
    return re.search(r"\?t=([\w-]+)", text).group(1)


async def verify(client, raw):
    return await client.post(f"{API}/verify", json={"token": raw})


async def register_confirmed(client, outbox, ev, **over):
    r = await client.post(reg_url(ev), json=reg_payload(**over))
    assert r.status_code == 202
    v = await verify(client, link_token(outbox.outbox[-1].text))
    assert v.json()["result"] == "confirmed"
    return link_token(outbox.outbox[-1].text)  # cancel token


def test_registration_status_matrix():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    e = _event()
    assert registration_status(e, now, 0) == "open"
    e.registration_enabled = False
    assert registration_status(e, now, 0) == "closed"
    e.registration_enabled = True
    e.registration_opens_at = now + timedelta(days=1)
    assert registration_status(e, now, 0) == "not_started"
    e.registration_opens_at = now - timedelta(days=1)
    assert registration_status(e, now, 0) == "open"
    # closes_at defaults to starts_at
    assert registration_status(e, e.starts_at, 0) == "closed"
    assert registration_status(e, e.starts_at - timedelta(seconds=1), 0) == "open"
    e.registration_closes_at = now
    assert registration_status(e, now, 0) == "closed"
    e.registration_closes_at = None
    e.capacity = 2
    assert registration_status(e, now, 1) == "open"
    assert registration_status(e, now, 2) == "full"
    e.capacity = None
    assert registration_status(e, now, 10_000) == "open"


async def test_info_endpoint(client, open_event):
    r = await client.get(f"{API}/events/{open_event.id}/registration")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] != "" and body["title"] == "Ranges Deep Dive"
    assert set(body) == {"status", "title", "starts_at", "ends_at", "location_text"}


async def test_info_404(client):
    r = await client.get(f"{API}/events/nope/registration")
    assert r.status_code == 404 and r.json()["error"]["code"] == "EVENT_NOT_FOUND"


async def test_submit_then_verify_confirms_with_ics(client, db_session, outbox, open_event):
    open_event.starts_at = _now() + timedelta(days=5)
    open_event.ends_at = _now() + timedelta(days=5, hours=2)
    r = await client.post(reg_url(open_event), json=reg_payload())
    assert r.status_code == 202 and r.json() == {"status": "check_email"}
    v = await verify(client, link_token(outbox.outbox[0].text))
    assert v.json() == {"kind": "registration", "result": "confirmed"}
    mail = outbox.outbox[1]
    assert mail.subject == "You're registered: Ranges Deep Dive"
    att = mail.attachments[0]
    assert att.filename == "cppindia-event.ics" and att.mime_type == "text/calendar"
    assert b"METHOD:PUBLISH" in att.content and b"URL" not in att.content
    assert "IST" in mail.text and "/cancel?t=" in mail.text
    reg = (await db_session.scalars(select(Registration))).one()
    assert reg.status == RegistrationStatus.confirmed and reg.verified_at is not None
    assert f"UID:{reg.id}@cppindia.co.in".encode() in att.content


async def test_confirmed_mail_shows_ist(client, outbox, open_event):
    open_event.starts_at = datetime(2027, 1, 14, 13, 30, tzinfo=timezone.utc)
    await register_confirmed(client, outbox, open_event)
    # starts in the past relative to now? 2027-01-14 is future of 2026-12-08
    assert "Thu, 14 Jan 2027, 7:00 PM IST" in outbox.outbox[1].text


async def test_verify_email_has_no_user_text(client, outbox, open_event):
    r = await client.post(
        reg_url(open_event),
        json=reg_payload(name="Evil https://phish.example", organisation="PhishOrg", heard_from="PhishHeard"),
    )
    assert r.status_code == 202
    mail = outbox.outbox[0]
    for s in ("phish", "Evil", "PhishOrg", "PhishHeard", "Asha"):
        assert s.lower() not in (mail.text + mail.html + mail.subject).lower()
    assert "Ranges Deep Dive" in mail.text and "/verify?t=" in mail.text
    assert mail.subject == "Confirm your CppIndia event registration"


async def test_already_confirmed_gets_already_registered_mail_same_response(client, outbox, open_event):
    await register_confirmed(client, outbox, open_event)
    n = len(outbox.outbox)
    r = await client.post(reg_url(open_event), json=reg_payload(name="Someone Else"))
    assert r.status_code == 202 and r.json() == {"status": "check_email"}
    assert len(outbox.outbox) == n + 1
    mail = outbox.outbox[-1]
    assert mail.subject == "You're already registered"
    cancel = link_token(mail.text)
    c = await client.post(f"{API}/registrations/cancel", json={"token": cancel})
    assert c.json() == {"result": "cancelled"}


async def test_pending_resubmit_reissues_and_old_link_dead(client, db_session, outbox, open_event):
    await client.post(reg_url(open_event), json=reg_payload())
    await client.post(reg_url(open_event), json=reg_payload(name="Asha R"))
    assert len(outbox.outbox) == 2
    old, new = (link_token(m.text) for m in outbox.outbox)
    r = await verify(client, old)
    assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"
    assert (await verify(client, new)).json() == {"kind": "registration", "result": "confirmed"}
    assert await db_session.scalar(select(func.count()).select_from(Registration)) == 1
    reg = (await db_session.scalars(select(Registration))).one()
    assert reg.name == "Asha R"
    # reusing the confirmed link is idempotent
    assert (await verify(client, new)).json()["result"] == "already_confirmed"


async def test_pending_resubmit_over_address_limit_keeps_live_link(client, db_session, outbox, open_event):
    for i in range(3):  # verify_email_per_address limit is 3
        r = await client.post(reg_url(open_event), json=reg_payload(name=f"Asha {'R' * (i + 1)}"))
        assert r.status_code == 202
    assert len(outbox.outbox) == 3
    last = link_token(outbox.outbox[-1].text)
    r = await client.post(reg_url(open_event), json=reg_payload(name="Changed Name"))
    assert r.status_code == 202 and r.json() == {"status": "check_email"}
    assert len(outbox.outbox) == 3  # no mail over the limit...
    reg = (await db_session.scalars(select(Registration))).one()
    await db_session.refresh(reg)
    assert reg.name == "Asha RRR"  # ...and the row is untouched
    assert (await verify(client, last)).json() == {"kind": "registration", "result": "confirmed"}


async def test_pending_resubmit_resets_purge_clock(client, db_session, outbox, open_event):
    await client.post(reg_url(open_event), json=reg_payload())
    reg = (await db_session.scalars(select(Registration))).one()
    reg.created_at = _now() - timedelta(hours=47)
    await db_session.flush()
    await client.post(reg_url(open_event), json=reg_payload(name="Asha R"))
    await db_session.refresh(reg)
    assert reg.created_at > _now() - timedelta(minutes=5)


async def test_too_fast_422_not_silent(client, open_event):
    r = await client.post(reg_url(open_event), json=reg_payload(form_elapsed_ms=1000))
    assert r.status_code == 422 and r.json()["error"]["code"] == "TOO_FAST"


async def test_honeypot_silent(client, db_session, outbox, open_event):
    r = await client.post(reg_url(open_event), json=reg_payload(website="http://spam"))
    assert r.status_code == 202 and r.json() == {"status": "check_email"}
    assert outbox.outbox == []
    assert await db_session.scalar(select(func.count()).select_from(Registration)) == 0


async def test_coc_required(client, open_event):
    r = await client.post(reg_url(open_event), json=reg_payload(coc_accepted=False))
    assert r.status_code == 422


async def test_unknown_event_404(client):
    r = await client.post(f"{API}/events/zzz/registrations", json=reg_payload())
    assert r.status_code == 404


@pytest.mark.parametrize(
    "over,message",
    [
        ({"registration_enabled": False}, "Registration has closed."),
        ({"capacity": 0}, "This event is full."),
        ({"registration_opens_at": _now() + timedelta(days=1)}, "Registration hasn't opened yet."),
    ],
)
async def test_not_open_statuses_409(client, db_session, outbox, over, message):
    ev = _event("ev-x", starts_at=_now() + timedelta(days=3), ends_at=_now() + timedelta(days=3, hours=1), **over)
    db_session.add(ev)
    await db_session.flush()
    r = await client.post(reg_url(ev), json=reg_payload())
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "REGISTRATION_NOT_OPEN" and err["message"] == message
    assert outbox.outbox == []


async def test_cancel_then_register_again(client, db_session, outbox, open_event):
    cancel = await register_confirmed(client, outbox, open_event)
    c = await client.post(f"{API}/registrations/cancel", json={"token": cancel})
    assert c.json() == {"result": "cancelled"}
    reg = (await db_session.scalars(select(Registration))).one()
    assert reg.status == RegistrationStatus.cancelled and reg.cancelled_at is not None
    again = await client.post(f"{API}/registrations/cancel", json={"token": cancel})
    assert again.json() == {"result": "already_cancelled"}
    await register_confirmed(client, outbox, open_event)
    rows = (await db_session.scalars(select(Registration))).all()
    assert {r.status for r in rows} == {RegistrationStatus.confirmed, RegistrationStatus.cancelled}


async def test_cancel_after_event_ended(client, db_session, outbox, open_event):
    cancel = await register_confirmed(client, outbox, open_event)
    open_event.ends_at = _now() - timedelta(minutes=1)
    await db_session.flush()
    r = await client.post(f"{API}/registrations/cancel", json={"token": cancel})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EVENT_ENDED"


async def test_cancel_bad_token(client):
    r = await client.post(f"{API}/registrations/cancel", json={"token": "nope"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"


async def test_event_closed_between_submit_and_verify(client, db_session, outbox, open_event):
    await client.post(reg_url(open_event), json=reg_payload())
    open_event.registration_enabled = False
    await db_session.flush()
    v = await verify(client, link_token(outbox.outbox[0].text))
    assert v.json() == {"kind": "registration", "result": "closed"}
    assert await db_session.scalar(select(func.count()).select_from(Registration)) == 0
    assert len(outbox.outbox) == 1


async def test_full_between_submit_and_verify(client, db_session, outbox, open_event):
    open_event.capacity = 1
    await db_session.flush()
    await client.post(reg_url(open_event), json=reg_payload(email="a@example.com"))
    await client.post(reg_url(open_event), json=reg_payload(email="b@example.com"))
    assert (await verify(client, link_token(outbox.outbox[0].text))).json()["result"] == "confirmed"
    assert (await verify(client, link_token(outbox.outbox[1].text))).json()["result"] == "full"


async def test_opt_in_applied_only_on_verify(client, db_session, outbox, open_event):
    await client.post(reg_url(open_event), json=reg_payload(announcements_opt_in=True))
    assert await db_session.scalar(select(func.count()).select_from(EmailPreference)) == 0
    await verify(client, link_token(outbox.outbox[0].text))
    pref = (await db_session.scalars(select(EmailPreference))).one()
    assert pref.email == "asha@example.com" and pref.announcements_opt_in is True
