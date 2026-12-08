import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from src.common.models import Base
from src.settings import get_settings

# Import every model module explicitly so its tables register on Base.metadata.
from src.audit import models as _audit_models  # noqa: E402,F401
from src.tokens import models as _tokens_models  # noqa: E402,F401
from src.email import models as _email_models  # noqa: E402,F401
from src.auth import models as _auth_models  # noqa: E402,F401
from src.cfp import models as _cfp_models  # noqa: E402,F401
from src.events import models as _events_models  # noqa: E402,F401
from src.registrations import models as _registrations_models  # noqa: E402,F401
from src.announcements import models as _announcements_models  # noqa: E402,F401

target_metadata = Base.metadata


def _url() -> str:
    return context.config.get_main_option("sqlalchemy.url") or get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _do_run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(_url(), poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_do_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
