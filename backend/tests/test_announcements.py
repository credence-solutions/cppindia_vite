import uuid

from sqlalchemy import select

from src.announcements.models import Announcement, AnnouncementStatus
from src.audit.models import AuditLog
from src.auth.permissions import Role
from src.email.models import ChangedVia, EmailLog, EmailPreference, EmailStatus
from src.email.service import set_preference

A = "/api/v1/admin"


async def opted(db, email, *, suppressed=False, opt_in=True):
    await set_preference(
        db, email, via=ChangedVia.form, opt_in=opt_in, suppressed=suppressed or None
    )


async def make_draft(db, staff, subject="Hello", body="Line one\n\n<b>Line two</b>"):
    a = Announcement(subject=subject, body_text=body, created_by=staff.id)
    db.add(a)
    await db.flush()
    return a


async def test_disallowed_link_rejected(staff_client):
    admin = await staff_client(Role.admin)
    r = await admin.post(
        f"{A}/announcements", json={"subject": "s", "body_text": "see https://evil.example now"}
    )
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "DISALLOWED_LINKS"
    assert "https://evil.example" in err["fields"]["body_text"]
    ok = await admin.post(
        f"{A}/announcements", json={"subject": "s", "body_text": "see https://cppindia.co.in/x"}
    )
    assert ok.status_code in (200, 201) and ok.json()["status"] == "draft"


async def test_create_validation_and_patch_draft_only(staff_client, db_session):
    admin = await staff_client(Role.admin)
    assert (await admin.post(f"{A}/announcements", json={"subject": "", "body_text": "x"})).status_code == 422
    assert (await admin.post(f"{A}/announcements", json={"subject": "a\nb", "body_text": "x"})).status_code == 422
    assert (await admin.post(f"{A}/announcements", json={"subject": "a", "body_text": "x" * 5001})).status_code == 422
    a = await make_draft(db_session, admin.staff_user)
    r = await admin.patch(f"{A}/announcements/{a.id}", json={"subject": "New"})
    assert r.status_code == 200 and r.json()["subject"] == "New"
    bad = await admin.patch(f"{A}/announcements/{a.id}", json={"body_text": "https://evil.example"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "DISALLOWED_LINKS"
    a.status = AnnouncementStatus.sent
    await db_session.flush()
    r = await admin.patch(f"{A}/announcements/{a.id}", json={"subject": "Again"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_DRAFT"


async def test_recipients_exclude_opted_out_and_suppressed(staff_client, db_session, outbox):
    admin = await staff_client(Role.admin)
    await opted(db_session, "in1@example.com")
    await opted(db_session, "in2@example.com")
    await opted(db_session, "out@example.com", opt_in=False)
    await opted(db_session, "sup@example.com", suppressed=True)
    a = await make_draft(db_session, admin.staff_user)
    got = (await admin.get(f"{A}/announcements/{a.id}")).json()
    assert got["recipient_count"] == 2
    r = await admin.post(f"{A}/announcements/{a.id}/send", json={"confirm": "SEND"})
    assert r.status_code == 202 and r.json() == {"recipients": 2}
    rows = (await db_session.scalars(select(EmailLog).where(EmailLog.announcement_id == a.id))).all()
    assert sorted(x.email for x in rows) == ["in1@example.com", "in2@example.com"]
    assert all(x.status in (EmailStatus.queued, EmailStatus.sent) for x in rows)
    await db_session.refresh(a)
    assert a.status in (AnnouncementStatus.sending, AnnouncementStatus.sent)
    assert a.recipient_count == 2 and a.sent_by == admin.staff_user.id
    audit = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "announcement.send"))).one()
    assert audit.details["recipients"] == 2
    # stored count is returned once sending
    await opted(db_session, "late@example.com")
    assert (await admin.get(f"{A}/announcements/{a.id}")).json()["recipient_count"] == 2


async def test_send_requires_typed_confirmation(staff_client, db_session, outbox):
    admin = await staff_client(Role.admin)
    await opted(db_session, "in1@example.com")
    a = await make_draft(db_session, admin.staff_user)
    for body in ({}, {"confirm": "send"}, {"confirm": "yes"}):
        r = await admin.post(f"{A}/announcements/{a.id}/send", json=body)
        assert r.status_code == 422 and r.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    await db_session.refresh(a)
    assert a.status == AnnouncementStatus.draft
    assert (await admin.post(f"{A}/announcements/{a.id}/send", json={"confirm": "SEND"})).status_code == 202
    r = await admin.post(f"{A}/announcements/{a.id}/send", json={"confirm": "SEND"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_DRAFT"


async def test_list_newest_first_and_404(staff_client, db_session):
    admin = await staff_client(Role.admin)
    a1 = await make_draft(db_session, admin.staff_user, subject="first")
    a2 = await make_draft(db_session, admin.staff_user, subject="second")
    rows = (await admin.get(f"{A}/announcements")).json()
    assert [x["subject"] for x in rows] == ["second", "first"]
    assert (await admin.get(f"{A}/announcements/{uuid.uuid4()}")).status_code == 404
    assert a1.id != a2.id


async def _setup_sending(real_sessionmaker, emails, queued_status=EmailStatus.queued):
    from tests.factories import make_staff

    async with real_sessionmaker() as s:
        staff, _ = await make_staff(s, Role.admin)
        a = Announcement(
            subject="Hello", body_text="Para one\n\n<b>Para two</b>", created_by=staff.id,
            status=AnnouncementStatus.sending, sent_by=staff.id, recipient_count=len(emails),
        )
        s.add(a)
        await s.flush()
        for e in emails:
            await opted(s, e)
            s.add(EmailLog(email=e, template="announcement", status=queued_status, announcement_id=a.id))
        await s.commit()
        return a.id


async def test_run_sends_and_marks_sent(real_sessionmaker, outbox):
    from src.announcements.service import run_announcement

    aid = await _setup_sending(real_sessionmaker, ["a@example.com", "b@example.com", "c@example.com"])
    await run_announcement(aid, real_sessionmaker, outbox)
    assert sorted(m.to for m in outbox.outbox) == ["a@example.com", "b@example.com", "c@example.com"]
    for m in outbox.outbox:
        assert m.subject == "Hello"
        assert "List-Unsubscribe" in m.headers and m.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
        assert "http://localhost:5173/unsubscribe?t=" in m.text and "/unsubscribe?t=" in m.html
        assert "&lt;b&gt;Para two&lt;/b&gt;" in m.html and "<b>Para two</b>" not in m.html
        assert m.html.count("<p") >= 2
    async with real_sessionmaker() as s:
        a = await s.get(Announcement, aid)
        assert a.status == AnnouncementStatus.sent and a.sent_at is not None
        rows = (await s.scalars(select(EmailLog))).all()
        assert all(r.status == EmailStatus.sent for r in rows)


async def test_resume_sends_only_queued(real_sessionmaker, outbox, monkeypatch):
    from src.announcements import service

    aid = await _setup_sending(real_sessionmaker, ["a@example.com", "b@example.com", "c@example.com"])
    async with real_sessionmaker() as s:
        row = (await s.scalars(select(EmailLog).where(EmailLog.email == "a@example.com"))).one()
        row.status = EmailStatus.sent
        await s.commit()
    monkeypatch.setattr(service, "SessionLocal", real_sessionmaker)
    monkeypatch.setattr(service, "get_email_sender", lambda: outbox)
    await service.resume_announcements()
    assert sorted(m.to for m in outbox.outbox) == ["b@example.com", "c@example.com"]
    async with real_sessionmaker() as s:
        assert (await s.get(Announcement, aid)).status == AnnouncementStatus.sent


async def test_unsubscribe_mid_send_skipped(real_sessionmaker, outbox):
    from src.announcements.service import run_announcement

    aid = await _setup_sending(real_sessionmaker, ["a@example.com", "b@example.com"])

    class Hook:
        done = False

        async def deliver(self, msg):
            if not self.done:
                self.done = True
                other = "b@example.com" if msg.to == "a@example.com" else "a@example.com"
                async with real_sessionmaker() as s:
                    await set_preference(s, other, via=ChangedVia.one_click, opt_in=False)
                    await s.commit()
            return await outbox.deliver(msg)

    await run_announcement(aid, real_sessionmaker, Hook())
    assert len(outbox.outbox) == 1
    async with real_sessionmaker() as s:
        statuses = sorted(r.status for r in (await s.scalars(select(EmailLog))).all())
        assert statuses == [EmailStatus.sent, EmailStatus.skipped_preference]
        assert (await s.get(Announcement, aid)).status == AnnouncementStatus.sent


async def test_test_send_goes_to_staff_only(staff_client, db_session, outbox):
    admin = await staff_client(Role.admin)  # no opt-in preference for this address
    await opted(db_session, "in1@example.com")
    a = await make_draft(db_session, admin.staff_user)
    r = await admin.post(f"{A}/announcements/{a.id}/test")
    assert r.status_code == 200
    assert [m.to for m in outbox.outbox] == [admin.staff_user.email]
    assert "List-Unsubscribe" in outbox.outbox[0].headers
    await db_session.refresh(a)
    assert a.status == AnnouncementStatus.draft


async def test_test_send_still_skips_suppressed_staff_address(staff_client, db_session, outbox):
    admin = await staff_client(Role.admin)
    await set_preference(
        db_session, admin.staff_user.email, via=ChangedVia.admin, suppressed=True
    )
    a = await make_draft(db_session, admin.staff_user)
    r = await admin.post(f"{A}/announcements/{a.id}/test")
    assert r.status_code == 200 and outbox.outbox == []
    assert EmailPreference  # imported for clarity


async def test_concurrent_runs_never_double_send(real_sessionmaker, outbox):
    import asyncio

    from src.announcements.service import run_announcement

    emails = [f"u{i}@example.com" for i in range(6)]
    aid = await _setup_sending(real_sessionmaker, emails)

    class Slow:
        async def deliver(self, msg):
            await asyncio.sleep(0.02)
            return await outbox.deliver(msg)

    await asyncio.gather(
        run_announcement(aid, real_sessionmaker, Slow()),
        run_announcement(aid, real_sessionmaker, Slow()),
    )
    assert sorted(m.to for m in outbox.outbox) == sorted(emails)
    async with real_sessionmaker() as s:
        rows = (await s.scalars(select(EmailLog))).all()
        assert len(rows) == 6 and all(r.status == EmailStatus.sent for r in rows)


async def test_whitespace_only_rejected(staff_client, db_session):
    admin = await staff_client(Role.admin)
    for body in ({"subject": "   ", "body_text": "x"}, {"subject": "s", "body_text": " \n\t "}):
        assert (await admin.post(f"{A}/announcements", json=body)).status_code == 422
    a = await make_draft(db_session, admin.staff_user)
    for body in ({"subject": "  "}, {"body_text": "\n  \n"}):
        assert (await admin.patch(f"{A}/announcements/{a.id}", json=body)).status_code == 422
