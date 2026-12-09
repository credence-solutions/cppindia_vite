import uuid

import pytest
from fastapi import Depends, FastAPI

from src.auth.dependencies import require_permission
from src.auth.permissions import Role
from src.main import app

_ID = str(uuid.uuid4())

# (method, path, expected status for a moderator). Later tasks append rows.
MATRIX: list[tuple[str, str, int]] = [
    ("GET", "/api/v1/auth/me", 200),
    ("GET", "/api/v1/auth/sessions", 200),
    ("DELETE", f"/api/v1/auth/sessions/{_ID}", 404),
    ("GET", "/api/v1/admin/staff", 403),
    ("POST", "/api/v1/admin/staff", 403),
    ("PATCH", f"/api/v1/admin/staff/{_ID}", 403),
    ("POST", f"/api/v1/admin/staff/{_ID}/reset-2fa", 403),
    ("GET", "/api/v1/admin/audit", 403),
    ("GET", "/api/v1/admin/email-stats", 403),
    ("POST", "/api/v1/admin/email-preferences/suppress", 403),
    ("GET", "/api/v1/admin/email-log?related_type=proposal&related_id=x", 200),
    ("POST", f"/api/v1/admin/email-log/{_ID}/resend", 404),
    ("GET", "/api/v1/admin/cfp", 403),
    ("POST", "/api/v1/admin/cfp", 403),
    ("PATCH", "/api/v1/admin/cfp/some-slug", 403),
    ("GET", "/api/v1/admin/proposals", 200),
    ("GET", f"/api/v1/admin/proposals/{_ID}", 404),
    ("POST", f"/api/v1/admin/proposals/{_ID}/notes", 422),
    ("PATCH", f"/api/v1/admin/proposals/{_ID}", 403),
    ("POST", "/api/v1/admin/proposals/notify", 403),
    ("GET", "/api/v1/admin/events", 200),
    ("GET", "/api/v1/admin/events/some-event", 404),
    ("PUT", "/api/v1/admin/events/some-event", 403),
    ("GET", "/api/v1/admin/events/some-event/registrations", 404),
    ("GET", "/api/v1/admin/events/some-event/registrations.csv", 403),
    ("POST", "/api/v1/admin/events/some-event/reminder", 403),
    ("POST", "/api/v1/admin/events/some-event/notify-change", 403),
    ("GET", "/api/v1/admin/announcements", 403),
    ("POST", "/api/v1/admin/announcements", 403),
    ("GET", f"/api/v1/admin/announcements/{_ID}", 403),
    ("PATCH", f"/api/v1/admin/announcements/{_ID}", 403),
    ("POST", f"/api/v1/admin/announcements/{_ID}/test", 403),
    ("POST", f"/api/v1/admin/announcements/{_ID}/send", 403),
]


def _calls(dependant):
    for dep in dependant.dependencies:
        yield dep.call
        yield from _calls(dep)


def admin_routes_without_permission(application) -> list[str]:
    missing = []
    for route in application.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/v1/admin"):
            continue
        dependant = getattr(route, "dependant", None)
        if dependant is None or not any(hasattr(c, "__permission__") for c in _calls(dependant)):
            missing.append(path)
    return missing


def test_admin_routes_all_guarded():
    assert admin_routes_without_permission(app) == []


def test_unguarded_admin_route_is_reported():
    t = FastAPI()

    @t.get("/api/v1/admin/x")
    async def x():
        return {}

    @t.get("/api/v1/admin/y", dependencies=[Depends(require_permission("proposal.view"))])
    async def y():
        return {}

    assert admin_routes_without_permission(t) == ["/api/v1/admin/x"]


@pytest.mark.parametrize("method,path,expected", MATRIX)
async def test_permission_matrix(method, path, expected, client, staff_client):
    assert (await client.request(method, path)).status_code == 401
    mod = await staff_client(Role.moderator)
    assert (await mod.request(method, path)).status_code == expected
    admin = await staff_client(Role.admin)
    assert (await admin.request(method, path)).status_code not in (401, 403)
