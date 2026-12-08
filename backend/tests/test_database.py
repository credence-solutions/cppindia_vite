from alembic import command
from sqlalchemy import text


async def test_db_session_round_trip(db_session):
    assert (await db_session.execute(text("select 1"))).scalar_one() == 1


def test_alembic_head_and_base(alembic_config):
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")


def test_app_engine_targets_test_database():
    from src.database import engine

    assert engine.url.database.endswith("_test")
