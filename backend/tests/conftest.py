import os

_DEFAULTS = {
    "ENVIRONMENT": "test",
    "COOKIE_SECURE": "false",
    "DATABASE_URL": "postgresql+psycopg://x:x@localhost/x",
    "SESSION_SECRET": "test-session-secret",
    "UNSUBSCRIBE_SECRET": "test-unsubscribe-secret",
    "TOTP_ENCRYPTION_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    "SITE_BASE_URL": "http://localhost:5173",
    "API_BASE_URL": "http://localhost:5173",
}
for _k, _v in _DEFAULTS.items():
    os.environ.setdefault(_k, _v)

import httpx  # noqa: E402
import pytest  # noqa: E402

from src.main import app  # noqa: E402


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
