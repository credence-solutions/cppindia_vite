import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from src.cfp.models import CfpCall, Proposal, ProposalStatus
from src.cfp.topics import TOPICS
from src.email.models import EmailPreference
from src.tokens.models import EmailToken, TokenPurpose

API = "/api/v1/public"


def _now():
    return datetime.now(timezone.utc)


@pytest.fixture
async def open_cfp(db_session):
    call = CfpCall(slug=f"open-{uuid.uuid4().hex[:6]}", title="Tech Talks", is_enabled=True, max_per_email=3)
    db_session.add(call)
    await db_session.flush()
    return call


@pytest.fixture
async def closed_cfp(db_session):
    call = CfpCall(
        slug=f"closed-{uuid.uuid4().hex[:6]}", title="Old CFP", is_enabled=True, max_per_email=3,
        closes_at=_now() - timedelta(days=1),
    )
    db_session.add(call)
    await db_session.flush()
    return call


def proposal_payload(**over):
    base = {
        "name": "Asha Rao",
        "email": "asha@example.com",
        "title": "Ranges in practice",
        "abstract": "A talk about ranges.",
        "format": "talk_60",
        "level": "intermediate",
        "bio": "C++ developer.",
        "co_speakers": None,
        "previous_talks_url": None,
        "topics": [TOPICS[0]],
        "coc_accepted": True,
        "recording_consent": True,
        "announcements_opt_in": False,
        "website": "",
        "form_elapsed_ms": 10_000,
    }
    base.update(over)
    return base


def url(call):
    return f"{API}/cfp/{call.slug}/proposals"


async def count(db, call=None):
    return await db.scalar(select(func.count()).select_from(Proposal))


def raw_token(mail):
    return re.search(r"\?t=([\w-]+)", mail.text).group(1)


async def submit_and_verify(client, outbox, call, **over):
    r = await client.post(url(call), json=proposal_payload(**over))
    assert r.status_code == 202
    v = await client.post(f"{API}/verify", json={"token": raw_token(outbox.outbox[-1])})
    assert v.status_code == 200, v.text
    return v.json()


async def test_submit_creates_pending_and_sends_verify_without_user_text(client, db_session, outbox, open_cfp):
    payload = proposal_payload(name="Evil https://phish.example", title="Click now")
    r = await client.post(url(open_cfp), json=payload)
    assert r.status_code == 202 and r.json() == {"status": "check_email"}
    mail = outbox.outbox[0]
    for s in ("phish", "Evil", "Click"):
        assert s not in mail.text and s not in mail.html and s not in mail.subject
    assert "/verify?t=" in mail.text
    assert "Tech Talks" in mail.text
    assert mail.subject == "Confirm your CppIndia talk proposal"
    p = (await db_session.scalars(select(Proposal))).one()
    assert p.status == ProposalStatus.pending_verification
    assert p.speaker_name == "Evil"
    assert p.announcements_opt_in_requested is False


@pytest.mark.parametrize("title", [
    "Click http://phish.example now", "See https://x.in", "Visit www.evil.example", "Go to evil.com today",
])
async def test_title_with_link_rejected(client, db_session, outbox, open_cfp, title):
    r = await client.post(url(open_cfp), json=proposal_payload(title=title))
    assert r.status_code == 422
    assert r.json()["error"]["fields"]["title"] == "Please remove links from the title."
    assert await count(db_session) == 0 and outbox.outbox == []


async def test_honeypot_silent(client, db_session, outbox, open_cfp):
    r = await client.post(url(open_cfp), json=proposal_payload(website="http://spam"))
    assert r.status_code == 202 and r.json() == {"status": "check_email"}
    assert await count(db_session) == 0
    assert outbox.outbox == []


async def test_too_fast_returns_422(client, open_cfp):
    r = await client.post(url(open_cfp), json=proposal_payload(form_elapsed_ms=500))
    assert r.status_code == 422 and r.json()["error"]["code"] == "TOO_FAST"


async def test_closed_cfp_409(client, closed_cfp):
    r = await client.post(url(closed_cfp), json=proposal_payload())
    assert r.status_code == 409 and r.json()["error"]["code"] == "CFP_CLOSED"


async def test_unknown_cfp_409(client):
    r = await client.post(f"{API}/cfp/nope/proposals", json=proposal_payload())
    assert r.status_code == 409 and r.json()["error"]["code"] == "CFP_CLOSED"


async def test_list_open_calls_only(client, open_cfp, closed_cfp):
    r = await client.get(f"{API}/cfp")
    slugs = [c["slug"] for c in r.json()]
    assert open_cfp.slug in slugs and closed_cfp.slug not in slugs
    assert set(r.json()[0]) == {"slug", "title", "closes_at"}


async def test_proposal_limit_counts_pending(client, db_session, open_cfp):
    for i in range(3):
        r = await client.post(url(open_cfp), json=proposal_payload(title=f"T{i}"))
        assert r.status_code == 202
    r = await client.post(url(open_cfp), json=proposal_payload(title="T4"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "PROPOSAL_LIMIT"
    assert r.json()["error"]["message"] == "You've reached the maximum number of proposals for this call."
    # withdrawn ones don't count
    p = (await db_session.scalars(select(Proposal))).first()
    p.status = ProposalStatus.withdrawn
    await db_session.flush()
    r = await client.post(url(open_cfp), json=proposal_payload(title="T5"))
    assert r.status_code == 202


async def test_address_email_limit(client, db_session, outbox, open_cfp):
    open_cfp.max_per_email = 10
    await db_session.flush()
    for i in range(4):
        r = await client.post(url(open_cfp), json=proposal_payload(title=f"T{i}"))
        assert r.status_code == 202 and r.json() == {"status": "check_email"}
    assert len(outbox.outbox) == 3
    assert await count(db_session) == 4


async def test_email_normalised(client, db_session, open_cfp):
    r = await client.post(url(open_cfp), json=proposal_payload(email=" A@B.COM "))
    assert r.status_code == 202
    assert (await db_session.scalars(select(Proposal))).one().email == "a@b.com"


async def test_unknown_topic_rejected(client, open_cfp):
    r = await client.post(url(open_cfp), json=proposal_payload(topics=["Basket weaving"]))
    assert r.status_code == 422


async def test_too_many_topics_rejected(client, open_cfp):
    r = await client.post(url(open_cfp), json=proposal_payload(topics=list(TOPICS[:6])))
    assert r.status_code == 422


async def test_non_http_url_rejected(client, open_cfp):
    r = await client.post(url(open_cfp), json=proposal_payload(previous_talks_url="javascript:alert(1)"))
    assert r.status_code == 422
    r = await client.post(url(open_cfp), json=proposal_payload(previous_talks_url="https://youtu.be/x"))
    assert r.status_code == 202


async def test_coc_required(client, open_cfp):
    r = await client.post(url(open_cfp), json=proposal_payload(coc_accepted=False))
    assert r.status_code == 422


async def test_abstract_limit_counts_code_points(client, open_cfp):
    ok = await client.post(url(open_cfp), json=proposal_payload(abstract="😀" * 2000))
    bad = await client.post(url(open_cfp), json=proposal_payload(abstract="😀" * 2001))
    assert ok.status_code == 202 and bad.status_code == 422


async def test_name_must_survive_cleaning(client, open_cfp):
    r = await client.post(url(open_cfp), json=proposal_payload(name="https://phish.example"))
    assert r.status_code == 422


async def test_verify_then_received_mail_and_opt_in(client, db_session, outbox, open_cfp):
    res = await submit_and_verify(client, outbox, open_cfp, announcements_opt_in=True, title="My Title")
    assert res == {"kind": "proposal", "result": "confirmed"}
    p = (await db_session.scalars(select(Proposal))).one()
    assert p.status == ProposalStatus.submitted
    pref = await db_session.scalar(select(EmailPreference).where(EmailPreference.email == "asha@example.com"))
    assert pref.announcements_opt_in is True
    mail = outbox.outbox[-1]
    assert mail.subject == "We received your CppIndia talk proposal"
    assert "My Title" in mail.text and "Asha Rao" in mail.text
    assert "/withdraw?t=" in mail.text
    assert await db_session.scalar(
        select(func.count()).select_from(EmailToken).where(EmailToken.purpose == TokenPurpose.withdraw_proposal)
    ) == 1


async def test_verify_without_opt_in_leaves_preferences(client, db_session, outbox, open_cfp):
    await submit_and_verify(client, outbox, open_cfp)
    assert await db_session.scalar(select(func.count()).select_from(EmailPreference)) == 0


async def test_verify_twice_already_confirmed(client, db_session, outbox, open_cfp):
    await submit_and_verify(client, outbox, open_cfp)
    n = len(outbox.outbox)
    v = await client.post(f"{API}/verify", json={"token": raw_token(outbox.outbox[0])})
    assert v.status_code == 200 and v.json() == {"kind": "proposal", "result": "already_confirmed"}
    assert len(outbox.outbox) == n


async def test_verify_unknown_token(client):
    v = await client.post(f"{API}/verify", json={"token": "garbage"})
    assert v.status_code == 400 and v.json()["error"]["code"] == "TOKEN_INVALID"


async def test_verify_after_cfp_closed(client, db_session, outbox, open_cfp):
    await client.post(url(open_cfp), json=proposal_payload())
    open_cfp.closes_at = _now() - timedelta(minutes=1)
    await db_session.flush()
    n = len(outbox.outbox)
    v = await client.post(f"{API}/verify", json={"token": raw_token(outbox.outbox[0])})
    assert v.json() == {"kind": "proposal", "result": "closed"}
    assert await count(db_session) == 0
    assert len(outbox.outbox) == n
    # replay after deletion is invalid, not "already confirmed"
    v = await client.post(f"{API}/verify", json={"token": raw_token(outbox.outbox[0])})
    assert v.status_code == 400 and v.json()["error"]["code"] == "TOKEN_INVALID"


async def test_replayed_token_while_still_pending_is_invalid(client, db_session, outbox, open_cfp):
    await client.post(url(open_cfp), json=proposal_payload())
    p = (await db_session.scalars(select(Proposal))).one()
    tok = await db_session.scalar(select(EmailToken).where(EmailToken.target_id == p.id))
    tok.used_at = _now()
    await db_session.flush()
    v = await client.post(f"{API}/verify", json={"token": raw_token(outbox.outbox[0])})
    assert v.status_code == 400 and v.json()["error"]["code"] == "TOKEN_INVALID"


async def test_withdraw_and_rules(client, db_session, outbox, open_cfp):
    await submit_and_verify(client, outbox, open_cfp)
    wtoken = raw_token(outbox.outbox[-1])
    p = (await db_session.scalars(select(Proposal))).one()

    p.decision_notified_at = _now()
    await db_session.flush()
    r = await client.post(f"{API}/proposals/withdraw", json={"token": wtoken})
    assert r.status_code == 409 and r.json()["error"]["code"] == "WITHDRAW_NOT_ALLOWED"

    # a refused withdraw does not burn the link
    p.decision_notified_at = None
    await db_session.flush()
    r = await client.post(f"{API}/proposals/withdraw", json={"token": wtoken})
    assert r.status_code == 200 and r.json() == {"result": "withdrawn"}
    assert p.status == ProposalStatus.withdrawn
    r = await client.post(f"{API}/proposals/withdraw", json={"token": wtoken})
    assert r.json() == {"result": "already_withdrawn"}


async def test_withdraw_after_call_closed_409(client, db_session, outbox, open_cfp):
    await submit_and_verify(client, outbox, open_cfp)
    wtoken = raw_token(outbox.outbox[-1])
    open_cfp.closes_at = _now() - timedelta(minutes=1)
    await db_session.flush()
    r = await client.post(f"{API}/proposals/withdraw", json={"token": wtoken})
    assert r.status_code == 409 and r.json()["error"]["code"] == "WITHDRAW_NOT_ALLOWED"


async def test_withdraw_rejects_verify_token(client, outbox, open_cfp):
    await client.post(url(open_cfp), json=proposal_payload())
    r = await client.post(f"{API}/proposals/withdraw", json={"token": raw_token(outbox.outbox[0])})
    assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"


async def test_time_trap_ignores_client_clock_skew(client, open_cfp):
    # Only the elapsed time matters; a client clock hours off is irrelevant.
    r = await client.post(url(open_cfp), json=proposal_payload(form_elapsed_ms=10_000))
    assert r.status_code == 202
    r = await client.post(url(open_cfp), json=proposal_payload(form_elapsed_ms=-1))
    assert r.status_code == 422 and r.json()["error"]["code"] == "TOO_FAST"
