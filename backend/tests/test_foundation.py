import pytest

from src.config import get_config
from src.settings import Settings

REQUIRED_SETTINGS = {
    "database_url": "postgresql+psycopg://x:x@localhost/x",
    "session_secret": "s",
    "unsubscribe_secret": "u",
    "totp_encryption_key": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    "site_base_url": "http://localhost:5173",
    "api_base_url": "http://localhost:5173",
}


async def test_health(client):
    r = await client.get("/api/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_unknown_route_uses_error_envelope(client):
    r = await client.get("/api/v1/nope")
    assert r.status_code == 404
    assert set(r.json()["error"]) >= {"code", "message"}


async def test_security_headers(client):
    r = await client.get("/api/v1/health")
    assert r.headers["content-security-policy"] == "default-src 'none'"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"


async def test_body_over_64kb_rejected(client):
    r = await client.post("/api/v1/health", content=b"x" * (64 * 1024 + 1))
    assert r.status_code == 413 and r.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_cookie_secure_false_refused_in_prod():
    with pytest.raises(ValueError):
        Settings(environment="prod", cookie_secure=False, **REQUIRED_SETTINGS)


def test_test_config_overlays_default():
    assert get_config().get("announcements.batch_size") == 2
    assert get_config().get("rate_limits.form_submit.limit") == 5


def _app_with_test_routes():
    from pydantic import BaseModel

    from src.main import create_app

    class Body(BaseModel):
        name: str

    app = create_app()

    @app.get("/api/v1/_boom")
    async def boom():
        raise RuntimeError("secret detail")

    @app.post("/api/v1/_echo")
    async def echo(body: Body):
        return {"name": body.name}

    return app


async def test_unhandled_500_has_envelope_and_security_headers():
    import httpx

    transport = httpx.ASGITransport(app=_app_with_test_routes(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.get("/api/v1/_boom")
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "INTERNAL_ERROR", "message": "Internal server error"}}
    assert r.headers["content-security-policy"] == "default-src 'none'"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"


async def test_streamed_body_over_64kb_rejected_on_model_route():
    import httpx

    async def chunks():
        for _ in range(65):
            yield b"x" * 1024
        yield b"x" * 1024

    transport = httpx.ASGITransport(app=_app_with_test_routes())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post("/api/v1/_echo", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert r.headers["content-security-policy"] == "default-src 'none'"
