"""Create an admin user, or promote/reset an existing one (replaces `createsuperuser`).

uv run python -m scripts.create_admin --email you@example.com
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import func, select

from app.config import settings
from app.database import AsyncSessionLocal, engine
from app.db_url import is_production_host
from app.models import User
from app.services.security import MIN_PASSWORD_LENGTH, hash_password


def _ask_password() -> str:
    while True:
        password = getpass.getpass("Password: ")
        if len(password) < MIN_PASSWORD_LENGTH:
            print(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
            continue
        if password != getpass.getpass("Password (again): "):
            print("Passwords don't match.")
            continue
        return password


async def run(args: argparse.Namespace) -> None:
    host = settings.database.host
    if is_production_host(host) and args.confirm_host != host:
        print(f"Refusing to write to non-local database '{host}'. Re-run with --confirm-host {host}")
        raise SystemExit(1)

    email = args.email.strip()
    async with AsyncSessionLocal() as db:
        user = (await db.scalars(select(User).where(func.lower(User.email) == email.lower()))).first()
        if user is None:
            first = (
                args.first_name
                if args.first_name is not None
                else (await asyncio.to_thread(input, "First name: ")).strip()
            )
            last = (
                args.last_name
                if args.last_name is not None
                else (await asyncio.to_thread(input, "Last name: ")).strip()
            )
            user = User(email=email, first_name=first, last_name=last, password_hash="")
            db.add(user)
            print(f"Creating admin {email}")
        else:
            print(f"Updating existing user {email} → admin")
        user.password_hash = hash_password(await asyncio.to_thread(_ask_password))
        user.is_admin = True
        user.is_active = True
        await db.commit()
    await engine.dispose()
    print("Done. Log in at", settings.admin_path + "/login")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--first-name")
    parser.add_argument("--last-name")
    parser.add_argument("--confirm-host", help="Required for any non-local database")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
