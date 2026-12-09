import pytest
from sqlalchemy import select

from src import cli
from src.auth.models import StaffUser
from src.auth.permissions import Role
from src.email.sender import MemoryEmailSender


@pytest.fixture(autouse=True)
def _memory_sender(monkeypatch):
    sender = MemoryEmailSender()
    monkeypatch.setattr(cli, "get_email_sender", lambda: sender)
    return sender


async def test_cli_create_admin_prints_invite(capsys, real_sessionmaker, _memory_sender):
    import asyncio

    code = await asyncio.to_thread(cli.main, ["create-admin", "--email", "Boss@x.in", "--name", "Boss"])
    out = capsys.readouterr().out
    assert code == 0 and "/dashboard/accept-invite?t=" in out
    assert len(_memory_sender.outbox) == 1
    async with real_sessionmaker() as s:
        u = await s.scalar(select(StaffUser).where(StaffUser.email == "boss@x.in"))
        assert u.role == Role.admin and u.password_hash is None
        from src.audit.models import AuditLog

        actions = (await s.scalars(select(AuditLog.action).where(AuditLog.target_id == str(u.id)))).all()
        assert actions == ["staff.invite"]  # same action as the admin route


async def test_cli_create_admin_existing_email_exits_1(capsys, real_sessionmaker):
    import asyncio

    argv = ["create-admin", "--email", "boss@x.in", "--name", "Boss"]
    assert await asyncio.to_thread(cli.main, argv) == 0
    capsys.readouterr()
    assert await asyncio.to_thread(cli.main, argv) == 1
    assert "already exists" in capsys.readouterr().err


async def test_cli_create_admin_rejects_invalid_email(capsys, real_sessionmaker, _memory_sender):
    import asyncio

    for bad in ("a@x.in, b@x.in", "a@x.in\r\nBcc: b@x.in", "nope"):
        code = await asyncio.to_thread(cli.main, ["create-admin", "--email", bad, "--name", "Boss"])
        assert code == 1
        assert "valid email" in capsys.readouterr().err
    assert _memory_sender.outbox == []
    async with real_sessionmaker() as s:
        assert (await s.scalar(select(StaffUser).where(StaffUser.name == "Boss"))) is None
