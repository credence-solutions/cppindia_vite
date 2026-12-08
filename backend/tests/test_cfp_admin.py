import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from src.audit.models import AuditLog
from src.auth.permissions import Role
from src.cfp.models import CfpCall, Proposal, ProposalFormat, ProposalLevel, ProposalStatus
from src.tokens.models import EmailToken, TokenPurpose

A = "/api/v1/admin"


def _now():
    return datetime.now(timezone.utc)


@pytest.fixture
async def call(db_session):
    c = CfpCall(slug=f"c-{uuid.uuid4().hex[:6]}", title="Talks", is_enabled=True, max_per_email=3)
    db_session.add(c)
    await db_session.flush()
    return c


async def make_proposal(db, call, status=ProposalStatus.submitted, **over):
    p = Proposal(
        cfp_call_id=call.id, email="asha@example.com", speaker_name="Asha Rao", title="Ranges",
        abstract="abs", format=ProposalFormat.talk_60, level=ProposalLevel.beginner, bio="bio", topics=["x"], status=status,
    )
    for k, v in over.items():
        setattr(p, k, v)
    db.add(p)
    await db.flush()
    return p


async def test_moderator_list_hides_email_and_pending(staff_client, db_session, call):
    mod = await staff_client(Role.moderator)
    a = await make_proposal(db_session, call)
    await make_proposal(db_session, call, ProposalStatus.pending_verification, title="Hidden")
    b = await make_proposal(db_session, call, ProposalStatus.maybe, title="Newer")
    r = await mod.get(f"{A}/proposals")
    assert r.status_code == 200
    items = r.json()
    assert [i["id"] for i in items] == [str(b.id), str(a.id)]
    assert all("email" not in i and "asha@example.com" not in str(i) for i in items)
    assert items[0]["cfp_slug"] == call.slug and items[0]["notes_count"] == 0
    assert (await mod.get(f"{A}/proposals", params={"status": "maybe"})).json()[0]["id"] == str(b.id)
    assert len((await mod.get(f"{A}/proposals", params={"status": "maybe"})).json()) == 1
    assert (await mod.get(f"{A}/proposals", params={"cfp": "nope"})).json() == []
    assert (await mod.get(f"{A}/proposals", params={"status": "bogus"})).status_code == 422


async def test_detail_email_only_for_admin(staff_client, db_session, call):
    p = await make_proposal(db_session, call)
    pending = await make_proposal(db_session, call, ProposalStatus.pending_verification)
    mod = await staff_client(Role.moderator)
    admin = await staff_client(Role.admin)
    d = (await mod.get(f"{A}/proposals/{p.id}")).json()
    assert "email" not in d and d["abstract"] == "abs" and d["notes"] == []
    assert (await admin.get(f"{A}/proposals/{p.id}")).json()["email"] == "asha@example.com"
    assert (await mod.get(f"{A}/proposals/{uuid.uuid4()}")).status_code == 404
    assert (await mod.get(f"{A}/proposals/{pending.id}")).status_code == 404


async def test_moderator_can_note_but_not_decide(staff_client, db_session, call):
    p = await make_proposal(db_session, call)
    mod = await staff_client(Role.moderator)
    r = await mod.post(f"{A}/proposals/{p.id}/notes", json={"body": "<b>good</b>"})
    assert r.status_code == 201
    assert (await mod.post(f"{A}/proposals/{p.id}/notes", json={"body": ""})).status_code == 422
    assert (await mod.post(f"{A}/proposals/{p.id}/notes", json={"body": "x" * 2001})).status_code == 422
    assert (await mod.patch(f"{A}/proposals/{p.id}", json={"status": "accepted"})).status_code == 403
    d = (await mod.get(f"{A}/proposals/{p.id}")).json()
    assert d["notes"][0]["body"] == "<b>good</b>" and d["notes"][0]["author_name"] == "Test Moderator"
    assert (await mod.get(f"{A}/proposals")).json()[0]["notes_count"] == 1


async def test_decide_sends_nothing(staff_client, db_session, call, outbox):
    p = await make_proposal(db_session, call)
    admin = await staff_client(Role.admin)
    r = await admin.patch(f"{A}/proposals/{p.id}", json={"status": "accepted"})
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert outbox.outbox == []
    a = await db_session.scalar(select(AuditLog).where(AuditLog.action == "proposal.decide"))
    assert a.details == {"from": "submitted", "to": "accepted"}
    assert (await admin.patch(f"{A}/proposals/{p.id}", json={"status": "withdrawn"})).status_code == 422
    for st in (ProposalStatus.pending_verification, ProposalStatus.withdrawn):
        q = await make_proposal(db_session, call, st)
        r = await admin.patch(f"{A}/proposals/{q.id}", json={"status": "accepted"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_DECIDABLE"


async def test_notify_sends_once_and_skips_maybe(staff_client, db_session, call, outbox):
    acc = await make_proposal(db_session, call, ProposalStatus.accepted, title="Yes <i>talk</i>")
    rej = await make_proposal(db_session, call, ProposalStatus.rejected, title="No talk")
    maybe = await make_proposal(db_session, call, ProposalStatus.maybe)
    unknown = uuid.uuid4()
    admin = await staff_client(Role.admin)
    mod = await staff_client(Role.moderator)
    ids = [str(acc.id), str(rej.id), str(maybe.id), str(unknown)]
    assert (await mod.post(f"{A}/proposals/notify", json={"ids": ids})).status_code == 403
    r = await admin.post(f"{A}/proposals/notify", json={"ids": ids})
    assert r.status_code == 200
    assert r.json() == {"sent": [str(acc.id), str(rej.id)], "skipped": [str(maybe.id), str(unknown)]}
    subjects = {m.subject for m in outbox.outbox}
    assert subjects == {"Your CppIndia talk proposal was accepted", "About your CppIndia talk proposal"}
    assert all("Asha Rao" in m.text for m in outbox.outbox)
    assert all("asha@example.com" == m.to for m in outbox.outbox)
    r2 = await admin.post(f"{A}/proposals/notify", json={"ids": ids})
    assert r2.json()["sent"] == [] and len(r2.json()["skipped"]) == 4
    assert len(outbox.outbox) == 2
    audits = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "proposal.notify"))).all()
    assert len(audits) == 2 and audits[0].details["sent"] == [str(acc.id), str(rej.id)]
    assert (await admin.post(f"{A}/proposals/notify", json={"ids": []})).status_code == 422
    assert (await admin.post(f"{A}/proposals/notify", json={"ids": [str(uuid.uuid4())] * 201})).status_code == 422


async def test_decision_locked_after_notify(staff_client, db_session, call, outbox):
    p = await make_proposal(db_session, call, ProposalStatus.accepted)
    admin = await staff_client(Role.admin)
    await admin.post(f"{A}/proposals/notify", json={"ids": [str(p.id)]})
    r = await admin.patch(f"{A}/proposals/{p.id}", json={"status": "rejected"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "DECISION_ALREADY_SENT"


async def test_cfp_call_validation(staff_client, db_session):
    admin = await staff_client(Role.admin)
    mod = await staff_client(Role.moderator)
    body = {"slug": "devcon-2027", "title": "DevCon", "is_enabled": True, "max_per_email": 2}
    assert (await mod.post(f"{A}/cfp", json=body)).status_code == 403
    assert (await mod.get(f"{A}/cfp")).status_code == 403
    r = await admin.post(f"{A}/cfp", json=body)
    assert r.status_code == 201 and r.json()["slug"] == "devcon-2027"
    r = await admin.post(f"{A}/cfp", json=body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CFP_EXISTS"
    for bad in ({"slug": "AB"}, {"slug": "Has Space"}, {"max_per_email": 0}, {"max_per_email": 11}):
        assert (await admin.post(f"{A}/cfp", json={**body, "slug": "other-one", **bad})).status_code == 422
    o, c = _now(), _now() - timedelta(days=1)
    r = await admin.post(
        f"{A}/cfp",
        json={**body, "slug": "bad-dates", "opens_at": o.isoformat(), "closes_at": c.isoformat()},
    )
    assert r.status_code == 422 and "closes_at" in r.json()["error"]["fields"]
    r = await admin.patch(f"{A}/cfp/devcon-2027", json={"title": "New", "max_per_email": 5})
    assert r.status_code == 200 and r.json()["title"] == "New" and r.json()["max_per_email"] == 5
    r = await admin.patch(f"{A}/cfp/devcon-2027", json={"slug": "renamed"})
    assert r.status_code == 422
    r = await admin.patch(f"{A}/cfp/devcon-2027", json={"opens_at": o.isoformat(), "closes_at": c.isoformat()})
    assert r.status_code == 422 and "closes_at" in r.json()["error"]["fields"]
    r = await admin.patch(f"{A}/cfp/nope-nope", json={"title": "x"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "CFP_NOT_FOUND"
    slugs = [x["slug"] for x in (await admin.get(f"{A}/cfp")).json()]
    assert "devcon-2027" in slugs
    actions = {a.action for a in (await db_session.scalars(select(AuditLog))).all()}
    assert {"cfp.create", "cfp.update"} <= actions


async def test_resend_failed_decision_mail(staff_client, db_session, call, outbox):
    p = await make_proposal(db_session, call, ProposalStatus.accepted)
    admin = await staff_client(Role.admin)
    outbox.fail_next = True
    r = await admin.post(f"{A}/proposals/notify", json={"ids": [str(p.id)]})
    assert r.json()["sent"] == [str(p.id)] and outbox.outbox == []
    log = (await admin.get(f"{A}/email-log", params={"related_type": "proposal", "related_id": str(p.id)})).json()
    assert log[0]["status"] == "failed" and log[0]["template"] == "proposal_accepted"
    r = await admin.post(f"{A}/email-log/{log[0]['id']}/resend")
    assert r.status_code == 200 and r.json()["status"] == "sent"
    assert outbox.outbox[0].subject == "Your CppIndia talk proposal was accepted"


async def test_resend_proposal_received_issues_fresh_withdraw_token(staff_client, db_session, call, outbox):
    p = await make_proposal(db_session, call)
    admin = await staff_client(Role.admin)
    from src.email.models import EmailLog, EmailStatus

    log = EmailLog(
        email=p.email, template="proposal_received", related_type="proposal",
        related_id=str(p.id), status=EmailStatus.failed,
    )
    db_session.add(log)
    old = EmailToken(
        token_hash="h" * 64, purpose=TokenPurpose.withdraw_proposal, target_id=p.id,
        email=p.email, expires_at=_now() + timedelta(days=5),
    )
    db_session.add(old)
    await db_session.flush()
    r = await admin.post(f"{A}/email-log/{log.id}/resend")
    assert r.status_code == 200 and r.json()["status"] == "sent"
    assert "/withdraw?t=" in outbox.outbox[0].text
    await db_session.refresh(old)
    assert old.used_at is not None
    toks = (
        await db_session.scalars(
            select(EmailToken).where(
                EmailToken.target_id == p.id, EmailToken.purpose == TokenPurpose.withdraw_proposal,
                EmailToken.used_at.is_(None),
            )
        )
    ).all()
    assert len(toks) == 1
