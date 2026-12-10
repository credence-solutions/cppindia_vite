import time

import pyotp
import pytest
from sqlalchemy import select

from src.audit.models import AuditLog
from src.auth.models import StaffUser
from src.auth.permissions import Role
from src.auth.router import invite_staff
from src.auth.sessions import create_session, load_session
from src.auth.totp import decrypt_secret
from src.common.tokens import sign_value
from src.config import get_config
from src.email.sender import MemoryEmailSender
from src.settings import get_settings
from tests.factories import make_staff

PW = "correct horse battery"
A = "/api/v1/auth"


async def _audits(db, action):
    rows = await db.execute(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at))
    return list(rows.scalars())


async def _login(client, email, password=PW):
    return await client.post(f"{A}/login", json={"email": email, "password": password})


async def test_full_login(client, db_session):
    user, secret = await make_staff(db_session, Role.admin, email="a@x.in")
    r = await _login(client, "A@x.in ")
    assert r.status_code == 200 and r.json()["step"] == "totp"
    tok = r.json()["login_token"]
    r = await client.post(f"{A}/totp", json={"login_token": tok, "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200 and "cppindia_session" in r.headers["set-cookie"]
    body = r.json()
    assert body["csrf_token"] and body["user"]["email"] == "a@x.in" and body["user"]["role"] == "admin"
    assert "staff.manage" in body["user"]["permissions"]
    me = await client.get(f"{A}/me")
    assert me.status_code == 200 and me.json()["csrf_token"] == body["csrf_token"]
    await db_session.refresh(user)
    assert user.last_login_at is not None and user.failed_logins == 0


async def test_unknown_email_and_bad_password_look_identical(client, db_session):
    await make_staff(db_session, Role.admin, email="a@x.in")
    r1 = await _login(client, "nobody@x.in")
    r2 = await _login(client, "a@x.in", "wrong password here")
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()
    assert r1.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert r1.json()["error"]["message"] == "Email or password is incorrect."


async def test_inactive_looks_identical(client, db_session):
    await make_staff(db_session, Role.admin, email="a@x.in", active=False)
    r1 = await _login(client, "nobody@x.in")
    r2 = await _login(client, "a@x.in")
    assert r2.status_code == 401 and r1.json() == r2.json()
    assert (await _audits(db_session, "login.failed"))[-1].details["reason"] == "inactive"


async def test_not_enrolled(client, db_session):
    await make_staff(db_session, Role.admin, email="a@x.in", totp=False)
    r = await _login(client, "a@x.in")
    assert r.status_code == 403 and r.json()["error"]["code"] == "TOTP_NOT_ENROLLED"
    assert (await _audits(db_session, "login.failed"))[-1].details["reason"] == "not_enrolled"


async def test_lockout_after_five_failures(client, db_session):
    user, secret = await make_staff(db_session, Role.admin, email="a@x.in")
    for _ in range(5):
        assert (await _login(client, "a@x.in", "bad password here")).status_code == 401
    r = await _login(client, "a@x.in")
    assert r.status_code == 429 and r.json()["error"]["code"] == "ACCOUNT_LOCKED"
    await db_session.refresh(user)
    assert user.locked_until is not None
    reasons = [a.details["reason"] for a in await _audits(db_session, "login.failed")]
    assert reasons == ["bad_password"] * 5 + ["locked"]


async def test_bad_totp_counts_and_locks(client, db_session):
    user, secret = await make_staff(db_session, Role.admin, email="a@x.in")
    tok = (await _login(client, "a@x.in")).json()["login_token"]
    for _ in range(5):
        r = await client.post(f"{A}/totp", json={"login_token": tok, "code": "000000"})
        assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CODE"
    await db_session.refresh(user)
    assert user.locked_until is not None
    r = await client.post(f"{A}/totp", json={"login_token": tok, "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 429


async def test_login_token_expires_and_is_tamper_proof(client, db_session):
    user, secret = await make_staff(db_session, Role.admin)
    s = get_settings().session_secret
    old = sign_value(str(user.id), secret=s, salt="login-totp", expires_at=int(time.time()) - 1)
    code = pyotp.TOTP(secret).now()
    r = await client.post(f"{A}/totp", json={"login_token": old, "code": code})
    assert r.status_code == 401
    wrong_salt = sign_value(str(user.id), secret=s, salt="other", expires_at=int(time.time()) + 100)
    r = await client.post(f"{A}/totp", json={"login_token": wrong_salt, "code": code})
    assert r.status_code == 401


async def test_totp_rechecks_user_state(client, db_session):
    user, secret = await make_staff(db_session, Role.admin, email="a@x.in")
    tok = (await _login(client, "a@x.in")).json()["login_token"]
    user.is_active = False
    await db_session.flush()
    r = await client.post(f"{A}/totp", json={"login_token": tok, "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 401


async def test_every_attempt_audited(client, db_session):
    user, secret = await make_staff(db_session, Role.admin, email="a@x.in")
    await _login(client, "a@x.in", "nope nope nope nope")
    tok = (await _login(client, "a@x.in")).json()["login_token"]
    await client.post(f"{A}/totp", json={"login_token": tok, "code": pyotp.TOTP(secret).now()})
    failed = await _audits(db_session, "login.failed")
    ok = await _audits(db_session, "login.success")
    assert [a.details["reason"] for a in failed] == ["bad_password"]
    assert len(ok) == 1 and ok[0].staff_user_id == user.id


async def test_corrupt_totp_secret_does_not_crash(client, db_session):
    user, _ = await make_staff(db_session, Role.admin, email="a@x.in")
    tok = (await _login(client, "a@x.in")).json()["login_token"]
    user.totp_secret = "not-a-fernet-token"
    await db_session.flush()
    r = await client.post(f"{A}/totp", json={"login_token": tok, "code": "123456"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CODE"


async def _invite(db_session, outbox, email="new@x.in"):
    url = await invite_staff(db_session, outbox, email=email, name="New Person", role=Role.moderator, invited_by=None)
    assert url.startswith(f"{get_settings().site_base_url}/dashboard/accept-invite?t=")
    return url.split("?t=")[1]


async def test_invite_start_does_not_consume_and_accept_enables(client, db_session, outbox):
    raw = await _invite(db_session, outbox)
    assert len(outbox.outbox) == 1 and raw in outbox.outbox[0].text
    r1 = await client.post(f"{A}/invite/start", json={"token": raw})
    r2 = await client.post(f"{A}/invite/start", json={"token": raw})
    assert r1.status_code == 200 and r1.json() == r2.json()
    assert r1.json()["email"] == "new@x.in" and r1.json()["totp_uri"].startswith("otpauth://")
    assert "<svg" in r1.json()["totp_qr_svg"]
    user = await db_session.scalar(select(StaffUser).where(StaffUser.email == "new@x.in"))
    secret = decrypt_secret(user.totp_secret)
    assert user.password_hash is None and not user.totp_enabled
    r = await client.post(f"{A}/invite/accept", json={"token": raw, "password": "a brand new passphrase", "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 204
    await db_session.refresh(user)
    assert user.totp_enabled and user.password_hash
    assert len(await _audits(db_session, "staff.invite_accepted")) == 1
    # token is single-use
    r = await client.post(f"{A}/invite/start", json={"token": raw})
    assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"
    # and the new user can log in
    assert (await _login(client, "new@x.in", "a brand new passphrase")).status_code == 200


async def test_invite_accept_rejects_bad_code_and_weak_password(client, db_session, outbox):
    raw = await _invite(db_session, outbox)
    await client.post(f"{A}/invite/start", json={"token": raw})
    user = await db_session.scalar(select(StaffUser).where(StaffUser.email == "new@x.in"))
    secret = decrypt_secret(user.totp_secret)
    r = await client.post(f"{A}/invite/accept", json={"token": raw, "password": "a brand new passphrase", "code": "000000"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CODE"
    r = await client.post(f"{A}/invite/accept", json={"token": raw, "password": "short", "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 422 and r.json()["error"]["code"] == "WEAK_PASSWORD"
    await db_session.refresh(user)
    assert not user.totp_enabled and user.password_hash is None
    # token still usable after failures
    r = await client.post(f"{A}/invite/accept", json={"token": raw, "password": "a brand new passphrase", "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 204


async def test_invite_accept_without_start_is_invalid(client, db_session, outbox):
    raw = await _invite(db_session, outbox)
    r = await client.post(f"{A}/invite/accept", json={"token": raw, "password": "a brand new passphrase", "code": "123456"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"


async def test_invite_bad_token(client):
    r = await client.post(f"{A}/invite/start", json={"token": "nope"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"


async def test_invite_existing_email_conflicts(db_session, outbox):
    await make_staff(db_session, Role.admin, email="a@x.in")
    try:
        await invite_staff(db_session, outbox, email=" A@x.in", name="X", role=Role.admin, invited_by=None)
    except Exception as e:
        assert e.status == 409 and e.code == "STAFF_EXISTS"
    else:
        raise AssertionError("expected APIError")


async def test_reset_request_same_response_for_unknown_email(client, db_session, outbox):
    await make_staff(db_session, Role.admin, email="a@x.in")
    r1 = await client.post(f"{A}/password-reset/request", json={"email": "nobody@x.in"})
    r2 = await client.post(f"{A}/password-reset/request", json={"email": "a@x.in"})
    assert r1.status_code == r2.status_code == 202 and r1.json() == r2.json() == {"status": "check_email"}
    assert len(outbox.outbox) == 1
    assert f"{get_settings().site_base_url}/dashboard/reset-password?t=" in outbox.outbox[0].text


async def test_reset_request_skips_inactive_and_unenrolled(client, db_session, outbox):
    await make_staff(db_session, Role.admin, email="a@x.in", active=False)
    await make_staff(db_session, Role.admin, email="b@x.in", totp=False)
    for e in ("a@x.in", "b@x.in"):
        assert (await client.post(f"{A}/password-reset/request", json={"email": e})).status_code == 202
    assert outbox.outbox == []


def _reset_token(outbox, i=-1):
    text = outbox.outbox[i].text
    return text.split("reset-password?t=")[1].split()[0].strip()


async def test_reset_confirm_revokes_sessions(client, db_session, outbox):
    user, secret = await make_staff(db_session, Role.admin, email="a@x.in")
    raw_sess, _ = await create_session(db_session, user, ip="1.1.1.1", user_agent="t")
    await client.post(f"{A}/password-reset/request", json={"email": "a@x.in"})
    tok = _reset_token(outbox)
    r = await client.post(f"{A}/password-reset/confirm", json={"token": tok, "password": "weak"})
    assert r.status_code == 422
    r = await client.post(f"{A}/password-reset/confirm", json={"token": tok, "password": "another long passphrase"})
    assert r.status_code == 204
    assert await load_session(db_session, raw_sess) is None
    assert len(await _audits(db_session, "staff.password_reset")) == 1
    assert (await _login(client, "a@x.in", "another long passphrase")).status_code == 200
    # single use
    r = await client.post(f"{A}/password-reset/confirm", json={"token": tok, "password": "yet another passphrase"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "TOKEN_INVALID"


async def test_second_reset_request_invalidates_first(client, db_session, outbox):
    await make_staff(db_session, Role.admin, email="a@x.in")
    await client.post(f"{A}/password-reset/request", json={"email": "a@x.in"})
    await client.post(f"{A}/password-reset/request", json={"email": "a@x.in"})
    first, second = _reset_token(outbox, 0), _reset_token(outbox, 1)
    r = await client.post(f"{A}/password-reset/confirm", json={"token": first, "password": "another long passphrase"})
    assert r.status_code == 400
    r = await client.post(f"{A}/password-reset/confirm", json={"token": second, "password": "another long passphrase"})
    assert r.status_code == 204


async def test_reset_token_cannot_be_used_as_invite(client, db_session, outbox):
    await make_staff(db_session, Role.admin, email="a@x.in")
    await client.post(f"{A}/password-reset/request", json={"email": "a@x.in"})
    r = await client.post(f"{A}/invite/start", json={"token": _reset_token(outbox)})
    assert r.status_code == 400


async def test_locked_account_wrong_password_looks_like_unknown_email(client, db_session):
    user, _ = await make_staff(db_session, Role.admin, email="a@x.in")
    for _ in range(5):
        await _login(client, "a@x.in", "bad password here")
    await db_session.refresh(user)
    before = user.failed_logins
    unknown = await _login(client, "nobody@x.in")
    locked_wrong = await _login(client, "a@x.in", "bad password here")
    assert locked_wrong.status_code == unknown.status_code == 401
    assert locked_wrong.json() == unknown.json()
    assert locked_wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"
    await db_session.refresh(user)
    assert user.failed_logins == before
    assert (await _audits(db_session, "login.failed"))[-1].details["reason"] == "locked"


async def test_totp_code_cannot_be_replayed(client, db_session):
    user, secret = await make_staff(db_session, Role.admin, email="a@x.in")
    code = pyotp.TOTP(secret).now()
    tok = (await _login(client, "a@x.in")).json()["login_token"]
    r = await client.post(f"{A}/totp", json={"login_token": tok, "code": code})
    assert r.status_code == 200
    await db_session.refresh(user)
    assert user.last_totp_step is not None
    tok = (await _login(client, "a@x.in")).json()["login_token"]
    r = await client.post(f"{A}/totp", json={"login_token": tok, "code": code})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CODE"
    await db_session.refresh(user)
    assert user.failed_logins == 1
    # an older (previous-step) code is also refused once a newer step was used
    from datetime import datetime, timedelta, timezone

    prev = pyotp.TOTP(secret).at(datetime.now(timezone.utc) - timedelta(seconds=30))
    tok = (await _login(client, "a@x.in")).json()["login_token"]
    r = await client.post(f"{A}/totp", json={"login_token": tok, "code": prev})
    assert r.status_code == 401


async def test_invite_accept_records_step_so_code_cannot_be_reused_for_login(client, db_session, outbox):
    raw = await _invite(db_session, outbox)
    await client.post(f"{A}/invite/start", json={"token": raw})
    user = await db_session.scalar(select(StaffUser).where(StaffUser.email == "new@x.in"))
    secret = decrypt_secret(user.totp_secret)
    code = pyotp.TOTP(secret).now()
    r = await client.post(f"{A}/invite/accept", json={"token": raw, "password": "a brand new passphrase", "code": code})
    assert r.status_code == 204
    tok = (await _login(client, "new@x.in", "a brand new passphrase")).json()["login_token"]
    r = await client.post(f"{A}/totp", json={"login_token": tok, "code": code})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CODE"


# ---------------------------------------------------------------- 2FA switched off (auth.require_totp = false)

@pytest.fixture
def no_totp(monkeypatch):
    monkeypatch.setitem(get_config()._data["auth"], "require_totp", False)


async def test_no_totp_login_is_password_only(client, db_session, no_totp):
    user, _ = await make_staff(db_session, Role.moderator, email="m@x.in", totp=False)
    r = await _login(client, "m@x.in")
    assert r.status_code == 200 and r.json()["step"] == "done"
    assert "cppindia_session" in r.headers["set-cookie"] and r.json()["user"]["role"] == "moderator"
    me = await client.get(f"{A}/me")
    assert me.status_code == 200 and me.json()["csrf_token"] == r.json()["csrf_token"]
    assert len(await _audits(db_session, "login.success")) == 1


async def test_no_totp_still_checks_password_lockout_and_setup(client, db_session, no_totp):
    await make_staff(db_session, Role.admin, email="a@x.in", totp=False)
    assert (await _login(client, "a@x.in", "wrong password!")).status_code == 401
    # invited but never set a password
    user, _ = await make_staff(db_session, Role.admin, email="b@x.in", totp=False)
    user.password_hash = None
    await db_session.flush()
    assert (await _login(client, "b@x.in")).status_code == 401
    for _ in range(5):
        await _login(client, "a@x.in", "wrong password!")
    assert (await _login(client, "a@x.in")).json()["error"]["code"] == "ACCOUNT_LOCKED"


async def test_no_totp_invite_sets_password_only(client, db_session, outbox, no_totp):
    raw = await _invite(db_session, outbox)
    r = await client.post(f"{A}/invite/start", json={"token": raw})
    assert r.status_code == 200 and r.json() == {"email": "new@x.in", "name": "New Person", "totp_required": False}
    r = await client.post(f"{A}/invite/accept", json={"token": raw, "password": "short"})
    assert r.status_code == 422
    r = await client.post(f"{A}/invite/accept", json={"token": raw, "password": "a brand new passphrase"})
    assert r.status_code == 204
    user = await db_session.scalar(select(StaffUser).where(StaffUser.email == "new@x.in"))
    assert user.password_hash and not user.totp_enabled and user.totp_secret is None
    assert (await client.post(f"{A}/invite/start", json={"token": raw})).status_code == 400
    assert (await _login(client, "new@x.in", "a brand new passphrase")).json()["step"] == "done"


async def test_no_totp_password_reset_works_without_2fa(client, db_session, outbox, no_totp):
    await make_staff(db_session, Role.admin, email="a@x.in", totp=False)
    assert (await client.post(f"{A}/password-reset/request", json={"email": "a@x.in"})).status_code == 202
    assert len(outbox.outbox) == 1


async def test_turning_totp_back_on_blocks_password_only_accounts(client, db_session):
    # Accounts set up while 2FA was off must enrol (admin "Reset 2FA" re-invites them).
    await make_staff(db_session, Role.admin, email="a@x.in", totp=False)
    r = await _login(client, "a@x.in")
    assert r.status_code == 403 and r.json()["error"]["code"] == "TOTP_NOT_ENROLLED"
