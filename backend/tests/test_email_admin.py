import pytest

from src.audit.models import AuditLog
from src.auth.permissions import Role
from src.email.models import ChangedVia, EmailLog, EmailStatus, SuppressedReason
from src.email.resend import register_resender, unregister_resender
from src.email.service import send_email, set_preference
from sqlalchemy import select

A = "/api/v1/admin"


@pytest.fixture
def test_resender():
    async def fn(db, sender, related_id):
        return await send_email(
            db, sender, to="who@x.in", template="staff_invite",
            context={"link": "http://x", "name": "W"}, related_type="proposal", related_id=related_id,
        )

    register_resender("_test_resend", "proposal", "proposal.notify", fn)
    yield
    unregister_resender("_test_resend")


async def _log(db, status, template="_test_resend", related_type="proposal", related_id="p1"):
    row = EmailLog(
        email="who@x.in", template=template, related_type=related_type, related_id=related_id,
        status=status, error="boom" if status == EmailStatus.failed else None,
    )
    db.add(row)
    await db.flush()
    return row


async def test_email_stats_counts(staff_client, db_session):
    admin = await staff_client(Role.admin)
    await set_preference(db_session, "a@x.in", via=ChangedVia.form, opt_in=True)
    await set_preference(db_session, "b@x.in", via=ChangedVia.form, opt_in=True)
    await set_preference(db_session, "c@x.in", via=ChangedVia.form, opt_in=False)
    await set_preference(
        db_session, "d@x.in", via=ChangedVia.admin, opt_in=False, suppressed=True, reason=SuppressedReason.bounce
    )
    r = await admin.get(f"{A}/email-stats")
    assert r.json() == {"subscribed": 2, "unsubscribed": 1, "suppressed": 1}
    mod = await staff_client(Role.moderator)
    assert (await mod.get(f"{A}/email-stats")).status_code == 403


async def test_manual_suppress_blocks_sends(staff_client, outbox, db_session):
    admin = await staff_client(Role.admin)
    r = await admin.post(f"{A}/email-preferences/suppress", json={"email": "Bad@X.in"})
    assert r.status_code == 200
    from src.email.templates import TEMPLATES

    TEMPLATES["_opt"] = "optional"
    try:
        # Suppression wins even over an opt-in.
        await set_preference(db_session, "bad@x.in", via=ChangedVia.form, opt_in=True)
        log = await send_email(db_session, outbox, to="bad@x.in", template="_opt", context={}, bypass_preferences=True)
    finally:
        TEMPLATES.pop("_opt")
    assert log.status == EmailStatus.skipped_suppressed and outbox.outbox == []
    audit = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "email.suppress"))).all()
    assert len(audit) == 1
    mod = await staff_client(Role.moderator)
    assert (await mod.post(f"{A}/email-preferences/suppress", json={"email": "z@x.in"})).status_code == 403


async def test_email_log_permissions_and_shape(staff_client, db_session):
    await _log(db_session, EmailStatus.failed)
    await _log(db_session, EmailStatus.sent, related_type="registration", related_id="r1")
    mod = await staff_client(Role.moderator)
    r = await mod.get(f"{A}/email-log", params={"related_type": "proposal", "related_id": "p1"})
    assert r.status_code == 200
    (row,) = r.json()
    assert set(row) == {"id", "template", "status", "error", "created_at"}
    assert row["status"] == "failed" and row["error"] == "boom"
    r = await mod.get(f"{A}/email-log", params={"related_type": "registration", "related_id": "r1"})
    assert len(r.json()) == 1
    r = await mod.get(f"{A}/email-log", params={"related_type": "staff_user", "related_id": "x"})
    assert r.status_code == 422


async def test_resend_only_failed_rows_with_registered_resender(staff_client, outbox, db_session, test_resender):
    admin = await staff_client(Role.admin)
    mod = await staff_client(Role.moderator)
    failed = await _log(db_session, EmailStatus.failed)
    sent = await _log(db_session, EmailStatus.sent)
    unknown = await _log(db_session, EmailStatus.failed, template="no_such_template")

    assert (await mod.post(f"{A}/email-log/{failed.id}/resend")).status_code == 403
    for row in (sent, unknown):
        r = await admin.post(f"{A}/email-log/{row.id}/resend")
        assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_RESENDABLE"
    assert (await admin.post(f"{A}/email-log/00000000-0000-0000-0000-000000000000/resend")).status_code == 404

    r = await admin.post(f"{A}/email-log/{failed.id}/resend")
    assert r.status_code == 200 and r.json()["status"] == "sent"
    assert [m.to for m in outbox.outbox] == ["who@x.in"]
    audit = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "email.resend"))).all()
    assert len(audit) == 1


@pytest.mark.parametrize("bad", ["", "   ", "not-an-email"])
async def test_suppress_rejects_invalid_email(staff_client, bad):
    admin = await staff_client(Role.admin)
    r = await admin.post(f"{A}/email-preferences/suppress", json={"email": bad})
    assert r.status_code == 422
