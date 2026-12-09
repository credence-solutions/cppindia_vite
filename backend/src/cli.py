import argparse
import asyncio
import sys
from datetime import datetime, timezone

from sqlalchemy import select

from src.auth.permissions import Role
from src.auth.router import invite_staff
from src.common.errors import APIError
from src.database import SessionLocal, engine
from src.cfp.models import CfpCall
from src.common.text import normalize_email, single_address
from src.email.sender import get_email_sender
from src.events.models import Event
from src.maintenance.retention import email_sha256, forget_email
from src.settings import get_settings


async def _create_admin(email: str, name: str) -> int:
    valid = single_address(email)
    if valid is None:
        print("Error: --email must be a single valid email address.", file=sys.stderr)
        return 1
    email = valid
    try:
        async with SessionLocal() as db:
            url = await invite_staff(
                db, get_email_sender(), email=email, name=name, role=Role.admin, invited_by=None
            )
    except APIError as e:
        if e.code == "STAFF_EXISTS":
            print(f"Error: a staff user with email {email} already exists.", file=sys.stderr)
            return 1
        raise
    finally:
        await engine.dispose()
    print(f"Invite sent to {email}. Invite link:\n{url}")
    return 0


async def _forget(email: str, yes: bool) -> int:
    email = normalize_email(email)
    try:
        async with SessionLocal() as db:
            counts = await forget_email(db, email, delete_rows=yes)
    finally:
        await engine.dispose()
    summary = ", ".join(f"{k}={v}" for k, v in counts.items())
    if not yes:
        print(f"Would delete for {email}: {summary}\nRe-run with --yes to delete.")
        return 1
    print(f"Deleted for {email} (sha256 {email_sha256(email)}): {summary}")
    return 0


SEED_EVENT_ID = "talk-2027-01-14-mahendra-garodi"
SEED_CFP_SLUG = "tech-talks"
SEED_MODERATOR = "moderator@example.com"


async def _seed_dev() -> int:
    if get_settings().environment != "dev":
        print("Error: seed-dev only runs with ENVIRONMENT=dev.", file=sys.stderr)
        return 1
    try:
        async with SessionLocal() as db:
            event = await db.get(Event, SEED_EVENT_ID)
            if event is None:
                event = Event(id=SEED_EVENT_ID)
                db.add(event)
                print(f"Created event {SEED_EVENT_ID}")
            else:
                print(f"Updated event {SEED_EVENT_ID}")
            event.title = "CppIndia Tech Talk \u2014 January 2027"
            event.starts_at = datetime(2027, 1, 14, 13, 30, tzinfo=timezone.utc)
            event.ends_at = datetime(2027, 1, 14, 14, 30, tzinfo=timezone.utc)
            event.location_text = "Online"
            event.registration_enabled = True
            event.capacity = 100
            call = await db.scalar(select(CfpCall).where(CfpCall.slug == SEED_CFP_SLUG))
            if call is None:
                call = CfpCall(slug=SEED_CFP_SLUG)
                db.add(call)
                print(f"Created CFP call {SEED_CFP_SLUG}")
            else:
                print(f"Updated CFP call {SEED_CFP_SLUG}")
            call.title = "CppIndia Tech Talks"
            call.is_enabled = True
            call.opens_at = None
            call.closes_at = None
            call.max_per_email = 3
            await db.commit()
            try:
                url = await invite_staff(
                    db, get_email_sender(), email=SEED_MODERATOR, name="Dev Moderator",
                    role=Role.moderator, invited_by=None,
                )
                print(f"Invited moderator {SEED_MODERATOR}. Invite link:\n{url}")
            except APIError as e:
                if e.code != "STAFF_EXISTS":
                    raise
                print(f"Note: moderator {SEED_MODERATOR} already exists; skipped.")
    finally:
        await engine.dispose()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Create an admin and send the invite email")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    f = sub.add_parser("forget", help="Delete all data held for an email address")
    f.add_argument("--email", required=True)
    f.add_argument("--yes", action="store_true", help="Actually delete (otherwise a dry run)")
    sub.add_parser("seed-dev", help="Seed the dev database (ENVIRONMENT=dev only)")
    args = parser.parse_args(argv)
    if args.command == "forget":
        return asyncio.run(_forget(args.email, args.yes))
    if args.command == "seed-dev":
        return asyncio.run(_seed_dev())
    return asyncio.run(_create_admin(args.email, args.name))


if __name__ == "__main__":
    sys.exit(main())
