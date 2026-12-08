import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from src.audit.models import AuditLog
from src.audit.service import record_audit
from src.common.errors import APIError
from src.common.tokens import hash_token
from src.tokens.models import EmailToken, TokenPurpose
from src.tokens.service import invalidate_tokens, issue_token, use_token

VP = TokenPurpose.verify_proposal


def in_hours(h: float) -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=h)


async def test_issue_and_use_token_once(db_session):
    raw = await issue_token(
        db_session, purpose=VP, target_id=uuid4(), email="a@b.com", expires_at=in_hours(1)
    )
    tok, first = await use_token(db_session, raw, purposes={VP})
    assert first is True
    assert tok.used_at is not None
    tok2, first2 = await use_token(db_session, raw, purposes={VP})
    assert first2 is False and tok2.id == tok.id


async def test_token_stored_hashed_and_email_normalized(db_session):
    raw = await issue_token(
        db_session, purpose=VP, target_id=uuid4(), email="  A@B.com ", expires_at=in_hours(1)
    )
    row = await db_session.scalar(select(EmailToken))
    assert row.token_hash == hash_token(raw) != raw
    assert row.email == "a@b.com"


async def test_wrong_purpose_expired_and_unknown(db_session):
    raw = await issue_token(
        db_session, purpose=VP, target_id=uuid4(), email="a@b.com", expires_at=in_hours(1)
    )
    with pytest.raises(APIError) as e:
        await use_token(db_session, raw, purposes={TokenPurpose.password_reset})
    assert e.value.code == "TOKEN_INVALID" and e.value.status == 400
    assert e.value.message == "This link isn't valid."

    old = await issue_token(
        db_session, purpose=VP, target_id=uuid4(), email="a@b.com", expires_at=in_hours(-1)
    )
    with pytest.raises(APIError) as e:
        await use_token(db_session, old, purposes={VP})
    assert e.value.code == "TOKEN_EXPIRED" and e.value.status == 410
    assert e.value.message == "This link has expired. Please submit the form again."

    with pytest.raises(APIError) as e:
        await use_token(db_session, "nope", purposes={VP})
    assert e.value.code == "TOKEN_INVALID"


async def test_used_expired_token_returns_not_first(db_session):
    raw = await issue_token(
        db_session, purpose=VP, target_id=uuid4(), email="a@b.com", expires_at=in_hours(1)
    )
    tok, _ = await use_token(db_session, raw, purposes={VP})
    tok.expires_at = in_hours(-1)
    await db_session.flush()
    _, first = await use_token(db_session, raw, purposes={VP})
    assert first is False


async def test_peek_does_not_consume(db_session):
    raw = await issue_token(
        db_session, purpose=VP, target_id=uuid4(), email="a@b.com", expires_at=in_hours(1)
    )
    _, f1 = await use_token(db_session, raw, purposes={VP}, consume=False)
    tok, f2 = await use_token(db_session, raw, purposes={VP}, consume=False)
    assert f1 is True and f2 is True and tok.used_at is None


async def test_invalidate_tokens(db_session):
    target = uuid4()
    raw = await issue_token(
        db_session, purpose=VP, target_id=target, email="a@b.com", expires_at=in_hours(1)
    )
    other = await issue_token(
        db_session, purpose=VP, target_id=uuid4(), email="a@b.com", expires_at=in_hours(1)
    )
    await invalidate_tokens(db_session, target_id=target, purpose=VP)
    _, first = await use_token(db_session, raw, purposes={VP})
    assert first is False
    _, first_other = await use_token(db_session, other, purposes={VP})
    assert first_other is True


async def test_record_audit(db_session):
    await record_audit(
        db_session,
        action="login.failed",
        staff_user_id=None,
        details={"reason": "bad_password"},
        ip="1.2.3.4",
    )
    row = await db_session.scalar(select(AuditLog))
    assert row.action == "login.failed" and row.details == {"reason": "bad_password"}
    assert row.ip == "1.2.3.4" and row.created_at is not None and row.id is not None


async def test_concurrent_use_only_one_first_use(real_sessionmaker):
    async with real_sessionmaker() as s:
        raw = await issue_token(
            s, purpose=VP, target_id=uuid4(), email="a@b.com", expires_at=in_hours(1)
        )
        await s.commit()

    async def attempt():
        async with real_sessionmaker() as s:
            _, first = await use_token(s, raw, purposes={VP})
            await asyncio.sleep(0.2)  # hold the row lock before committing
            await s.commit()
            return first

    results = await asyncio.gather(attempt(), attempt())
    assert sorted(results) == [False, True]
