import argparse
import asyncio
import sys

from src.auth.permissions import Role
from src.auth.router import invite_staff
from src.common.errors import APIError
from src.database import SessionLocal, engine
from src.email.sender import get_email_sender


async def _create_admin(email: str, name: str) -> int:
    try:
        async with SessionLocal() as db:
            url = await invite_staff(
                db, get_email_sender(), email=email, name=name, role=Role.admin, invited_by=None
            )
    except APIError as e:
        if e.code == "STAFF_EXISTS":
            print(f"Error: a staff user with email {email.strip().lower()} already exists.", file=sys.stderr)
            return 1
        raise
    finally:
        await engine.dispose()
    print(f"Invite sent to {email.strip().lower()}. Invite link:\n{url}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Create an admin and send the invite email")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    args = parser.parse_args(argv)
    return asyncio.run(_create_admin(args.email, args.name))


if __name__ == "__main__":
    sys.exit(main())
