import os

import pytest
from sqlalchemy.engine import make_url

_DEFAULTS = {
    "ENVIRONMENT": "test",
    "COOKIE_SECURE": "false",
    "DATABASE_URL": "postgresql+psycopg://cppindia:cppindia@localhost:5432/cppindia",
    "SESSION_SECRET": "test-session-secret",
    "UNSUBSCRIBE_SECRET": "test-unsubscribe-secret",
    "TOTP_ENCRYPTION_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    "SITE_BASE_URL": "http://localhost:5173",
    "API_BASE_URL": "http://localhost:5173",
}
os.environ["ENVIRONMENT"] = "test"  # the dev container env must not leak into tests
for _k, _v in _DEFAULTS.items():
    os.environ.setdefault(_k, _v)


def _test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url
    return make_url(os.environ["DATABASE_URL"]).set(database="cppindia_test").render_as_string(
        hide_password=False
    )


TEST_DATABASE_URL = _test_database_url()
_db_name = make_url(TEST_DATABASE_URL).database or ""
if not _db_name.endswith("_test"):
    pytest.exit(
        f"Refusing to run: test database name {_db_name!r} must end with '_test' "
        "(tests migrate, downgrade and truncate it).",
        returncode=2,
    )
# Point the app's own engine at the test DB too, never at the dev DB.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from pathlib import Path  # noqa: E402

import httpx  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from src.common.models import Base  # noqa: E402
from src.database import get_db  # noqa: E402
from src.main import app  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL.replace("%", "%%"))
    return cfg


@pytest.fixture(scope="session", autouse=True)
def _migrated_test_db():
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL.replace("%", "%%"))
    command.upgrade(cfg, "head")


@pytest.fixture
async def db_engine():
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine):
    """Session bound to an outer transaction that is always rolled back."""
    async with db_engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()


@pytest.fixture
async def real_sessionmaker(db_engine):
    """Unwrapped sessions that really commit; all tables are truncated afterwards."""
    yield async_sessionmaker(db_engine, expire_on_commit=False)
    tables = [t.name for t in Base.metadata.sorted_tables if t.name != "alembic_version"]
    if tables:
        names = ", ".join(f'"{n}"' for n in tables)
        async with db_engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
async def client(db_session):
    async def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    from src.common.rate_limit import limiter

    limiter.reset()


@pytest.fixture
def outbox():
    """A fresh in-memory email sender, installed as the app's `get_email_sender`."""
    from src.email.sender import MemoryEmailSender, get_email_sender

    sender = MemoryEmailSender()
    app.dependency_overrides[get_email_sender] = lambda: sender
    try:
        yield sender
    finally:
        app.dependency_overrides.pop(get_email_sender, None)


@pytest.fixture
async def staff_client(db_session):
    """Factory: `await staff_client(Role.admin)` -> AsyncClient with session cookie and CSRF header."""
    from src.auth.sessions import create_session
    from tests.factories import make_staff

    async def _override():
        yield db_session

    app.dependency_overrides[get_db] = _override
    clients: list[httpx.AsyncClient] = []

    async def factory(role, **user_kwargs):
        user, _ = await make_staff(db_session, role, **user_kwargs)
        raw, csrf = await create_session(db_session, user, ip="127.0.0.1", user_agent="pytest")
        c = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-CSRF-Token": csrf},
        )
        c.cookies.set("cppindia_session", raw, domain="test.local", path="/api")
        c.staff_user = user  # type: ignore[attr-defined]
        c.csrf_token = csrf  # type: ignore[attr-defined]
        clients.append(c)
        return c

    try:
        yield factory
    finally:
        for c in clients:
            await c.aclose()
        app.dependency_overrides.pop(get_db, None)
