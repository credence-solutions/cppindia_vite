from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from src.audit.models import AuditLog
from src.audit.service import record_audit
from src.auth.models import StaffSession, StaffUser
from src.auth.permissions import Role
from src.auth.staff_router import apply_staff_change
from src.common.errors import APIError
from src.tokens.models import EmailToken, TokenPurpose
from tests.factories import make_staff

S = "/api/v1/admin/staff"


async def _audits(db, action):
    rows = await db.execute(select(AuditLog).where(AuditLog.action == action))
    return list(rows.scalars())


async def test_moderator_cannot_list_staff(staff_client):
    mod = await staff_client(Role.moderator)
    assert (await mod.get(S)).status_code == 403
    assert (await mod.post(S, json={"email": "a@x.in", "name": "A", "role": "moderator"})).status_code == 403


async def test_admin_lists_staff(staff_client):
    admin = await staff_client(Role.admin)
    r = await admin.get(S)
    assert r.status_code == 200
    row = r.json()[0]
    assert set(row) == {"id", "email", "name", "role", "is_active", "totp_enabled", "invite_pending", "last_login_at"}
    assert row["invite_pending"] is False


async def test_invited_staff_listed_as_invite_pending(staff_client, outbox):
    admin = await staff_client(Role.admin)
    r = await admin.post(S, json={"email": "new@x.in", "name": "New Person", "role": "moderator"})
    assert r.status_code in (200, 201)
    rows = {u["email"]: u for u in (await admin.get(S)).json()}
    assert rows["new@x.in"]["invite_pending"] is True


async def test_admin_invites_staff_and_email_sent(staff_client, outbox, db_session):
    admin = await staff_client(Role.admin)
    r = await admin.post(S, json={"email": "New@X.in", "name": "New Person", "role": "moderator"})
    assert r.status_code == 201 and r.json()["email"] == "new@x.in"
    assert [m.to for m in outbox.outbox] == ["new@x.in"]
    assert len(await _audits(db_session, "staff.invite")) == 1
    dup = await admin.post(S, json={"email": "new@x.in", "name": "N", "role": "admin"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "STAFF_EXISTS"
    bad = await admin.post(S, json={"email": "nope", "name": "N", "role": "admin"})
    assert bad.status_code == 422


async def test_cannot_demote_or_deactivate_self(staff_client):
    admin = await staff_client(Role.admin)
    me = f"{S}/{admin.staff_user.id}"
    for body in ({"role": "moderator"}, {"is_active": False}):
        r = await admin.patch(me, json=body)
        assert r.status_code == 409 and r.json()["error"]["code"] == "CANNOT_MODIFY_SELF"
    r = await admin.post(f"{me}/reset-2fa")
    assert r.status_code == 409 and r.json()["error"]["code"] == "CANNOT_MODIFY_SELF"


async def test_patch_requires_a_field_and_known_user(staff_client):
    admin = await staff_client(Role.admin)
    r = await admin.patch(f"{S}/{admin.staff_user.id}", json={})
    assert r.status_code == 422
    r = await admin.patch(f"{S}/00000000-0000-0000-0000-000000000000", json={"role": "admin"})
    assert r.status_code == 404


async def test_role_change_and_reactivation_audited(staff_client, db_session):
    admin = await staff_client(Role.admin)
    other, _ = await make_staff(db_session, Role.moderator)
    r = await admin.patch(f"{S}/{other.id}", json={"role": "admin"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert (await _audits(db_session, "staff.role_change"))[0].details == {"from": "moderator", "to": "admin"}
    assert (await admin.patch(f"{S}/{other.id}", json={"is_active": False})).json()["is_active"] is False
    assert len(await _audits(db_session, "staff.deactivate")) == 1
    assert (await admin.patch(f"{S}/{other.id}", json={"is_active": True})).json()["is_active"] is True
    assert len(await _audits(db_session, "staff.reactivate")) == 1


async def test_last_admin_protected(staff_client, db_session):
    a = await staff_client(Role.admin)
    b, _ = await make_staff(db_session, Role.admin)
    # A deactivates B: fine (A remains).
    assert (await a.patch(f"{S}/{b.id}", json={"is_active": False})).status_code == 200
    # Reactivate B.
    assert (await a.patch(f"{S}/{b.id}", json={"is_active": True})).status_code == 200
    # B demotes A: fine (B remains).
    from src.auth.sessions import create_session
    import httpx
    from src.main import app

    raw, csrf = await create_session(db_session, b, ip="127.0.0.1", user_agent="t")
    cb = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"X-CSRF-Token": csrf}
    )
    cb.cookies.set("cppindia_session", raw, domain="test.local", path="/api")
    try:
        assert (await cb.patch(f"{S}/{a.staff_user.id}", json={"role": "moderator"})).status_code == 200
        # A is now a moderator and cannot act.
        assert (await a.patch(f"{S}/{b.id}", json={"is_active": False})).status_code == 403
    finally:
        await cb.aclose()
    # B is the only admin: a direct service call demoting or deactivating B is refused.
    for kwargs in ({"role": Role.moderator, "is_active": None}, {"role": None, "is_active": False}):
        with pytest.raises(APIError) as exc:
            await apply_staff_change(db_session, b, **kwargs)
        assert exc.value.status == 409 and exc.value.code == "LAST_ADMIN"


async def test_deactivate_revokes_sessions(staff_client, db_session):
    admin = await staff_client(Role.admin)
    mod = await staff_client(Role.moderator)
    assert (await mod.get("/api/v1/auth/me")).status_code == 200
    assert (await admin.patch(f"{S}/{mod.staff_user.id}", json={"is_active": False})).status_code == 200
    assert (await mod.get("/api/v1/auth/me")).status_code == 401
    live = await db_session.scalars(
        select(StaffSession).where(
            StaffSession.staff_user_id == mod.staff_user.id, StaffSession.revoked_at.is_(None)
        )
    )
    assert list(live) == []


async def test_reset_2fa_requires_reenrolment(staff_client, client, outbox, db_session):
    admin = await staff_client(Role.admin)
    user, _ = await make_staff(db_session, Role.moderator, email="m@x.in")
    user.failed_logins = 3
    old = await _old_invite(db_session, user)
    r = await admin.post(f"{S}/{user.id}/reset-2fa")
    assert r.status_code == 200
    await db_session.refresh(user)
    assert user.totp_secret is None and not user.totp_enabled and user.password_hash is None
    assert user.failed_logins == 0
    await db_session.refresh(old)
    assert old.used_at is not None
    assert [m.to for m in outbox.outbox] == ["m@x.in"]
    assert len(await _audits(db_session, "staff.reset_2fa")) == 1
    login = await client.post(
        "/api/v1/auth/login", json={"email": "m@x.in", "password": "correct horse battery"}
    )
    assert login.status_code == 401  # password cleared; must re-enrol via the new invite


async def _old_invite(db, user):
    tok = EmailToken(
        purpose=TokenPurpose.staff_invite, target_id=user.id, email=user.email, token_hash="h" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db.add(tok)
    await db.flush()
    return tok


async def test_reset_2fa_revokes_sessions(staff_client, db_session, outbox):
    admin = await staff_client(Role.admin)
    mod = await staff_client(Role.moderator)
    assert (await admin.post(f"{S}/{mod.staff_user.id}/reset-2fa")).status_code == 200
    assert (await mod.get("/api/v1/auth/me")).status_code == 401


async def test_audit_list_paginates(staff_client, db_session):
    admin = await staff_client(Role.admin)
    base = datetime(2030, 1, 1, tzinfo=timezone.utc)
    for i in range(5):
        await record_audit(db_session, action="t.paged", staff_user_id=admin.staff_user.id, details={"i": i})
    rows = await _audits(db_session, "t.paged")
    for i, row in enumerate(sorted(rows, key=lambda r: r.details["i"])):
        row.created_at = base + timedelta(minutes=i)
    await db_session.flush()
    r = await admin.get("/api/v1/admin/audit", params={"action": "t.paged", "limit": 2})
    body = r.json()
    assert [i["details"]["i"] for i in body["items"]] == [4, 3]
    assert body["items"][0]["staff_name"] == admin.staff_user.name
    assert set(body["items"][0]) == {
        "id", "created_at", "action", "staff_user_id", "staff_name", "target_type", "target_id", "details", "ip",
    }
    r = await admin.get("/api/v1/admin/audit", params={"action": "t.paged", "limit": 2, "before": body["next_before"]})
    body = r.json()
    assert [i["details"]["i"] for i in body["items"]] == [2, 1]
    r = await admin.get("/api/v1/admin/audit", params={"action": "t.paged", "limit": 2, "before": body["next_before"]})
    body = r.json()
    assert [i["details"]["i"] for i in body["items"]] == [0] and body["next_before"] is None
    assert (await admin.get("/api/v1/admin/audit", params={"limit": 201})).status_code == 422


async def test_audit_requires_permission(staff_client):
    mod = await staff_client(Role.moderator)
    assert (await mod.get("/api/v1/admin/audit")).status_code == 403


async def test_patch_unknown_role_rejected(staff_client):
    admin = await staff_client(Role.admin)
    assert (await admin.patch(f"{S}/{admin.staff_user.id}", json={"role": "root"})).status_code == 422


async def test_audit_pagination_with_tied_timestamps(staff_client, db_session):
    admin = await staff_client(Role.admin)
    ts = datetime(2031, 1, 1, tzinfo=timezone.utc)
    for i in range(5):
        await record_audit(db_session, action="t.tied", staff_user_id=admin.staff_user.id, details={"i": i})
    for row in await _audits(db_session, "t.tied"):
        row.created_at = ts
    await db_session.flush()
    seen, before = [], None
    for _ in range(10):
        params = {"action": "t.tied", "limit": 2}
        if before:
            params["before"] = before
        body = (await admin.get("/api/v1/admin/audit", params=params)).json()
        seen += [i["id"] for i in body["items"]]
        before = body["next_before"]
        if before is None:
            break
    assert len(seen) == 5 and len(set(seen)) == 5


async def test_audit_malformed_cursor_rejected(staff_client):
    admin = await staff_client(Role.admin)
    for bad in ("garbage", "2031-01-01T00:00:00+00:00_notauuid", "notadate_" + "0" * 32):
        r = await admin.get("/api/v1/admin/audit", params={"before": bad})
        assert r.status_code == 422, bad


async def test_invite_rejects_header_injection_and_lists(staff_client, outbox):
    admin = await staff_client(Role.admin)
    for email in ("a@x.in, b@x.in", "a@x.in\r\nBcc: b@x.in", "a@x.in;b@x.in", "A <a@x.in>"):
        r = await admin.post(S, json={"email": email, "name": "N", "role": "moderator"})
        assert r.status_code == 422, email
        assert r.json()["error"]["code"] == "VALIDATION_ERROR"
        # pydantic's "Value error, " prefix is stripped by the handler
        assert r.json()["error"]["fields"]["email"] == "Enter a valid email address."
    assert outbox.outbox == []
