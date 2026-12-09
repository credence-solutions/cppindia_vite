from datetime import datetime, timedelta, timezone

import pyotp

from src.auth.passwords import hash_password, validate_password, verify_password
from src.auth.permissions import PERMISSIONS, Role, has_permission
from src.auth.sessions import create_session, load_session, revoke_all_sessions
from src.auth.totp import decrypt_secret, encrypt_secret, new_totp_secret, provisioning_uri, qr_svg, verify_totp
from src.common.errors import APIError
from src.common.tokens import hash_token
from src.main import app
from tests.factories import make_staff
from tests.test_route_permissions import admin_routes_without_permission

import pytest


async def test_me_requires_session(client):
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_me_returns_role_permissions_and_csrf(staff_client):
    c = await staff_client(Role.moderator)
    body = (await c.get("/api/v1/auth/me")).json()
    assert body["role"] == "moderator" and "proposal.view" in body["permissions"]
    assert "staff.manage" not in body["permissions"] and body["csrf_token"] == c.csrf_token


async def test_post_without_csrf_rejected(staff_client):
    c = await staff_client(Role.admin)
    r = await c.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_FAILED"
    c.headers.pop("X-CSRF-Token")
    r = await c.post("/api/v1/auth/logout")
    assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_FAILED"
    assert (await c.get("/api/v1/auth/me")).status_code == 200


async def test_logout_revokes(staff_client):
    c = await staff_client(Role.admin)
    assert (await c.post("/api/v1/auth/logout")).status_code == 200
    assert (await c.get("/api/v1/auth/me")).status_code == 401


async def test_deactivated_user_session_dead(staff_client, db_session):
    c = await staff_client(Role.moderator)
    assert (await c.get("/api/v1/auth/me")).status_code == 200
    c.staff_user.is_active = False
    await db_session.flush()
    assert (await c.get("/api/v1/auth/me")).status_code == 401


async def test_cookie_flags_on_logout(staff_client):
    c = await staff_client(Role.admin)
    r = await c.post("/api/v1/auth/logout")
    header = r.headers["set-cookie"].lower()
    assert "cppindia_session=" in header and "httponly" in header
    assert "samesite=lax" in header and "path=/api" in header
    assert "secure" not in header and "domain" not in header


async def test_set_cookie_flags(db_session):
    from fastapi import Response

    from src.auth.sessions import set_session_cookie

    resp = Response()
    set_session_cookie(resp, "abc")
    header = resp.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=lax" in header and "path=/api" in header
    assert "domain" not in header and "secure" not in header and "max-age=43200" in header


async def test_session_stores_only_hash_and_slides(db_session):
    user, _ = await make_staff(db_session, Role.admin)
    raw, csrf = await create_session(db_session, user, ip="1.2.3.4", user_agent="ua")
    sess = await load_session(db_session, raw)
    assert sess.id_hash == hash_token(raw) and sess.id_hash != raw
    sess.expires_at = datetime.now(timezone.utc) + timedelta(minutes=1)
    await db_session.flush()
    again = await load_session(db_session, raw)
    assert again.expires_at > datetime.now(timezone.utc) + timedelta(hours=11)


async def test_expired_revoked_and_unknown_sessions(db_session):
    user, _ = await make_staff(db_session, Role.admin)
    raw, _ = await create_session(db_session, user, ip="x", user_agent="y")
    assert await load_session(db_session, "nope") is None
    sess = await load_session(db_session, raw)
    sess.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db_session.flush()
    assert await load_session(db_session, raw) is None
    raw2, _ = await create_session(db_session, user, ip="x", user_agent="y")
    await revoke_all_sessions(db_session, user.id)
    assert await load_session(db_session, raw2) is None


async def test_sessions_list_and_revoke_own_only(staff_client, db_session):
    a = await staff_client(Role.admin)
    b = await staff_client(Role.moderator)
    rows = (await a.get("/api/v1/auth/sessions")).json()
    assert len(rows) == 1 and rows[0]["current"] is True
    other = (await b.get("/api/v1/auth/sessions")).json()[0]["public_id"]
    assert (await a.delete(f"/api/v1/auth/sessions/{other}")).status_code == 404
    assert (await b.get("/api/v1/auth/me")).status_code == 200
    assert (await a.delete(f"/api/v1/auth/sessions/{rows[0]['public_id']}")).status_code == 200
    assert (await a.get("/api/v1/auth/me")).status_code == 401


def test_permission_table_matches_spec():
    assert PERMISSIONS[Role.moderator] == {"proposal.view", "proposal.note", "registration.view"}
    assert PERMISSIONS[Role.admin] == PERMISSIONS[Role.moderator] | {
        "proposal.decide", "proposal.notify", "proposal.view_contact", "event.manage", "cfp.manage",
        "registration.export", "announcement.send", "staff.manage", "audit.view",
    }
    assert has_permission(Role.admin, "staff.manage") and not has_permission(Role.moderator, "staff.manage")


def test_every_admin_route_declares_a_permission():
    assert admin_routes_without_permission(app) == []


def test_password_hash_and_validation():
    h = hash_password("correct horse battery")
    assert h.startswith("$argon2") and verify_password("correct horse battery", h)
    assert not verify_password("wrong", h) and not verify_password("x", "garbage")
    with pytest.raises(APIError) as e:
        validate_password("short")
    assert e.value.status == 422 and e.value.code == "WEAK_PASSWORD"
    validate_password("x" * 12)


def test_totp_secret_encrypted_roundtrip():
    s = new_totp_secret()
    enc = encrypt_secret(s)
    assert enc != s and s not in enc and decrypt_secret(enc) == s


def test_totp_verify_window_uri_and_qr():
    s = new_totp_secret()
    now = pyotp.TOTP(s).now()
    assert verify_totp(s, now) and not verify_totp(s, "abcdef") and not verify_totp(s, "")
    prev = pyotp.TOTP(s).at(datetime.now(timezone.utc) - timedelta(seconds=30))
    assert verify_totp(s, prev)
    far = pyotp.TOTP(s).at(datetime.now(timezone.utc) - timedelta(seconds=120))
    assert not verify_totp(s, far)
    uri = provisioning_uri(s, "a@b.com")
    assert uri.startswith("otpauth://totp/") and "issuer=CppIndia" in uri
    assert "<svg" in qr_svg(uri)


async def test_logout_revokes_all_sessions_of_user(staff_client, db_session):
    c = await staff_client(Role.admin)
    raw2, _ = await create_session(db_session, c.staff_user, ip="9.9.9.9", user_agent="other")
    assert await load_session(db_session, raw2) is not None
    assert (await c.post("/api/v1/auth/logout")).status_code == 200
    assert await load_session(db_session, raw2) is None
    assert (await c.get("/api/v1/auth/me")).status_code == 401


def test_has_permission_fails_closed_on_unknown_role():
    assert has_permission("bogus", "proposal.view") is False  # type: ignore[arg-type]


async def test_session_helpers_do_not_commit(db_session):
    """create_session/revoke_all_sessions only flush; the caller owns the transaction."""
    from unittest.mock import AsyncMock

    user, _ = await make_staff(db_session, Role.admin)
    db_session.commit = AsyncMock()
    raw, _ = await create_session(db_session, user, ip="x", user_agent="y")
    await revoke_all_sessions(db_session, user.id)
    db_session.commit.assert_not_called()
    assert raw


def test_totp_step_returns_matching_step():
    from src.auth.totp import totp_step

    s = new_totp_secret()
    t = pyotp.TOTP(s)
    now = datetime.now(timezone.utc)
    assert totp_step(s, t.at(now), now) == t.timecode(now)
    assert totp_step(s, t.at(now - timedelta(seconds=30)), now) == t.timecode(now) - 1
    assert totp_step(s, t.at(now + timedelta(seconds=30)), now) == t.timecode(now) + 1
    assert totp_step(s, t.at(now - timedelta(seconds=120)), now) is None
    assert totp_step(s, "abcdef", now) is None
