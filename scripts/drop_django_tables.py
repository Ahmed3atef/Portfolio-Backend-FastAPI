"""Remove the old Django tables, only after the data has been copied.

    uv run python -m scripts.drop_django_tables              # list what would be dropped
    uv run python -m scripts.drop_django_tables --confirm    # back up, then drop

Safety checks:
  * Every Django content table must have the same number of rows (or fewer)
    than its new counterpart. That proves migrate_from_django.py ran first.
  * Takes a pg_dump backup of exactly those tables first (refuses if pg_dump
    is missing, unless --skip-backup).
  * One transaction, DROP without CASCADE: if anything unexpected depends on
    these tables, Postgres refuses and nothing is dropped.
  * Never touches the new tables or alembic_version.
  * Non-local databases need --confirm-host <host>.
"""

import argparse
import asyncio
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from app.config import settings
from scripts._common import (
    DJANGO_CONTENT_TABLES,
    NEW_TABLES,
    ScriptError,
    connect,
    existing_tables,
    guard_production,
    resolve,
    row_count,
)

# Prefixes of tables created by Django and the old Django add-ons
# (django-sql-explorer, django-silk) that the FastAPI app doesn't use.
LEGACY_PREFIXES = ("auth_", "django_", "core_user", "home_", "explorer_", "silk_")
PROTECTED = frozenset({*NEW_TABLES, "alembic_version"})


def legacy_tables(tables: set[str]) -> list[str]:
    return sorted(t for t in tables if t.startswith(LEGACY_PREFIXES) and t not in PROTECTED)


def backup(dsn: str, tables: list[str], out_dir: Path) -> Path:
    pg_dump = shutil.which("pg_dump")
    if pg_dump is None:
        msg = "pg_dump not found. Install the PostgreSQL client tools, or pass --skip-backup."
        raise ScriptError(msg)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"django_tables_{datetime.now(UTC):%Y%m%d_%H%M%S}.dump"
    cmd = [pg_dump, "--format=custom", f"--file={path}", "--no-owner"]
    cmd += [f"--table={t}" for t in tables]
    cmd.append(dsn)
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
    if result.returncode != 0:
        msg = f"pg_dump failed: {result.stderr.strip()}"
        raise ScriptError(msg)
    return path


async def run(args: argparse.Namespace) -> None:
    cfg = resolve(args.database_url or settings.database_url)
    guard_production(cfg, args.confirm_host, "drop tables")

    conn = await connect(cfg)
    try:
        tables = await existing_tables(conn)
        to_drop = legacy_tables(tables)
        if not to_drop:
            print("No Django tables left. Nothing to do.")
            return

        print(f"Database: {cfg.host}/{cfg.sqlalchemy_url.database}")
        print("Copy check (Django rows → new rows):")
        for old, new in DJANGO_CONTENT_TABLES.items():
            if old not in tables:
                continue
            if new not in tables:
                msg = f"New table {new} does not exist. Run alembic + migrate_from_django first."
                raise ScriptError(msg)
            old_n, new_n = await row_count(conn, old), await row_count(conn, new)
            ok = new_n >= old_n
            print(f"   {'✓' if ok else '✗'} {old:<20} {old_n:>4} → {new:<17} {new_n}")
            if not ok:
                msg = f"{new} has fewer rows than {old}. Run migrate_from_django.py first."
                raise ScriptError(msg)

        print(f"\nTables to drop ({len(to_drop)}):")
        for t in to_drop:
            print(f"   - {t}")

        if not args.confirm:
            print("\nNothing dropped. Re-run with --confirm to back up and drop them.")
            return

        if args.skip_backup:
            print("\n!! --skip-backup: no backup taken.")
        else:
            path = backup(cfg.asyncpg_dsn, to_drop, Path(args.backup_dir))
            print(f"\nBackup written: {path}")
            print(f"   restore with: pg_restore --no-owner -d <DATABASE_URL> {path}")

        quoted = ", ".join(f'"{t}"' for t in to_drop)
        async with conn.transaction():
            await conn.execute(f"DROP TABLE {quoted}")  # no CASCADE on purpose
        print(f"\nDropped {len(to_drop)} tables.")
    finally:
        await conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--database-url", help="default: DATABASE_URL")
    parser.add_argument("--confirm", action="store_true", help="Actually drop (after backup)")
    parser.add_argument("--skip-backup", action="store_true", help="Don't run pg_dump first")
    parser.add_argument("--backup-dir", default="backups", help="Where to write the pg_dump file")
    parser.add_argument("--confirm-host", help="Required for any non-local database: its exact hostname")
    args = parser.parse_args(argv)
    try:
        asyncio.run(run(args))
    except ScriptError as exc:
        print(f"\nERROR: {exc}\nNothing was dropped.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
