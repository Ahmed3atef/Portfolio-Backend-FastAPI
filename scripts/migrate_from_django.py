"""One-time copy of the portfolio data from the old Django tables into the new schema.

    uv run python -m scripts.migrate_from_django --dry-run     # report only, rolls back
    uv run python -m scripts.migrate_from_django               # copy for real

What it does, in ONE transaction (any error → nothing is written):
  1. Checks the source has the Django tables (home 0006 applied) and that the
     target is at the Alembic head with empty tables (or --replace).
  2. Copies every row, keeping the original ids, and turns Cloudinary names
     into full URLs exactly as django-cloudinary-storage built them.
  3. Resets the id sequences so new rows don't collide.
  4. Re-reads the target and checks every row and field against the source.

The Django tables are only read, never modified. Remove them later with
scripts/drop_django_tables.py once you're happy with the new app.

Non-local databases are refused unless you pass --confirm-host <host>.
"""

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from typing import Any

import asyncpg

from app.config import settings
from app.services.storage import ResourceType, build_url, configure_cloudinary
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

REQUIRED_DJANGO_MIGRATION = ("home", "0006_alter_experience_options_alter_reward_options_and_more")
MEDIA_PREFIX = "media/"  # django-cloudinary-storage PREFIX (defaults to MEDIA_URL)

# Insert order respects foreign keys.
COLUMNS: dict[str, tuple[str, ...]] = {
    "users": (
        "id", "email", "password_hash", "first_name", "last_name",
        "is_active", "is_admin", "last_login", "created_at",
    ),
    "profiles": (
        "id", "user_id", "title", "image_url", "image_public_id", "description",
        "phone", "location", "facebook_url", "github_url", "instagram_url",
        "linkedin_url", "cv_url", "cv_public_id", "game_url",
    ),
    "skill_categories": ("id", "title"),
    "skills": ("id", "category_id", "name"),
    "experiences": ("id", "title", "company", "start_date", "end_date", "location", "tasks"),
    "projects": ("id", "title", "description", "image_url", "image_public_id", "source_link", "demo_link"),
    "rewards": ("id", "title", "description", "image_url", "image_public_id", "link", "date_earned"),
}  # fmt: skip


class DryRunRollbackError(Exception):
    pass


@dataclass
class Report:
    counts: dict[str, tuple[int, int]] = field(default_factory=dict)  # table → (source, target)
    urls: list[tuple[str, int, str]] = field(default_factory=list)  # (table, id, url)
    live_mismatches: list[str] = field(default_factory=list)


def _public_id(name: str) -> str:
    # Mirrors MediaCloudinaryStorage._prepend_prefix.
    name = name.replace("\\", "/")
    return name if name.startswith(MEDIA_PREFIX) else MEDIA_PREFIX + name


def _file(name: str, resource_type: ResourceType) -> tuple[str, str]:
    public_id = _public_id(name)
    return build_url(public_id, resource_type), public_id


# --- read + transform ----------------------------------------------------------


async def read_and_transform(src: asyncpg.Connection) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}

    out["users"] = [
        {
            "id": r["id"],
            "email": r["email"],
            "password_hash": r["password"],  # Django pbkdf2 hash, upgraded on next login
            "first_name": r["first_name"],
            "last_name": r["last_name"],
            "is_active": r["is_active"],
            "is_admin": r["is_staff"] or r["is_superuser"],
            "last_login": r["last_login"],
            "created_at": r["date_joined"],
        }
        for r in await src.fetch("SELECT * FROM core_user ORDER BY id")
    ]

    profiles = []
    for r in await src.fetch("SELECT * FROM home_profile ORDER BY id"):
        image_url, image_id = _file(r["image"], ResourceType.IMAGE)
        cv_url, cv_id = _file(r["cv"], ResourceType.RAW)
        profiles.append(
            {
                "id": r["id"],
                "user_id": r["user_id"],
                "title": r["title"],
                "image_url": image_url,
                "image_public_id": image_id,
                "description": r["description"],
                "phone": r["phone"],
                "location": r["location"],
                "facebook_url": r["facebook_url"],
                "github_url": r["github_url"],
                "instagram_url": r["instagram_url"],
                "linkedin_url": r["linkedin_url"],
                "cv_url": cv_url,
                "cv_public_id": cv_id,
                "game_url": r["game_url"],
            },
        )
    out["profiles"] = profiles

    out["skill_categories"] = [
        dict(r) for r in await src.fetch("SELECT id, title FROM home_skillcategory ORDER BY id")
    ]
    out["skills"] = [
        dict(r) for r in await src.fetch("SELECT id, category_id, name FROM home_skill ORDER BY id")
    ]
    out["experiences"] = [
        {**dict(r), "tasks": r["tasks"]}  # jsonb arrives as text; written back unchanged
        for r in await src.fetch(
            "SELECT id, title, company, start_date, end_date, location, tasks "
            "FROM home_experience ORDER BY id",
        )
    ]

    for django_table, table in (("home_project", "projects"), ("home_reward", "rewards")):
        rows = []
        link_cols = ("source_link", "demo_link") if table == "projects" else ("link", "date_earned")
        for r in await src.fetch(f"SELECT * FROM {django_table} ORDER BY id"):  # noqa: S608
            url, public_id = _file(r["image"], ResourceType.IMAGE)
            row = {
                "id": r["id"],
                "title": r["title"],
                "description": r["description"],
                "image_url": url,
                "image_public_id": public_id,
            }
            row |= {c: r[c] for c in link_cols}
            rows.append(row)
        out[table] = rows

    return out


# --- checks --------------------------------------------------------------------


async def check_source(src: asyncpg.Connection) -> None:
    tables = await existing_tables(src)
    missing = [t for t in DJANGO_CONTENT_TABLES if t not in tables]
    if missing:
        msg = f"Source is not the Django database: missing tables {missing}"
        raise ScriptError(msg)
    applied = (
        await src.fetchval(
            "SELECT count(*) FROM django_migrations WHERE app = $1 AND name = $2",
            *REQUIRED_DJANGO_MIGRATION,
        )
        if "django_migrations" in tables
        else 0
    )
    if not applied:
        msg = f"Django migration {'.'.join(REQUIRED_DJANGO_MIGRATION)} is not applied on the source"
        raise ScriptError(msg)


async def check_target(tgt: asyncpg.Connection, *, replace: bool) -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    tables = await existing_tables(tgt)
    if "alembic_version" not in tables:
        msg = "Target has no schema yet. Run `uv run alembic upgrade head` first."
        raise ScriptError(msg)
    version = await tgt.fetchval("SELECT version_num FROM alembic_version")
    if version != head:
        msg = (
            f"Target is at Alembic revision {version!r}, expected head {head!r}. Run `alembic upgrade head`."
        )
        raise ScriptError(msg)

    non_empty = [t for t in NEW_TABLES if await row_count(tgt, t)]
    if non_empty and not replace:
        msg = f"Target tables already contain data: {non_empty}. Use --replace to overwrite them."
        raise ScriptError(msg)
    if non_empty:
        # Only ever the NEW tables. The Django tables are never touched.
        await tgt.execute(f"TRUNCATE {', '.join(NEW_TABLES)} RESTART IDENTITY")
        print(f"   --replace: emptied {', '.join(non_empty)}")


# --- write + verify ------------------------------------------------------------


async def write(tgt: asyncpg.Connection, data: dict[str, list[dict[str, Any]]]) -> None:
    for table, columns in COLUMNS.items():
        rows = data[table]
        if not rows:
            continue
        placeholders = ", ".join(
            f"${i}::jsonb" if c == "tasks" else f"${i}" for i, c in enumerate(columns, 1)
        )
        await tgt.executemany(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",  # noqa: S608
            [tuple(row[c] for c in columns) for row in rows],
        )
        # Next generated id continues after the highest copied id.
        await tgt.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "  # noqa: S608
            f"(SELECT max(id) FROM {table}))",
        )


def _normalise(table: str, column: str, value: Any) -> Any:
    if table == "experiences" and column == "tasks" and isinstance(value, str):
        return json.loads(value)
    return value


async def verify(
    src: asyncpg.Connection,
    tgt: asyncpg.Connection,
    data: dict[str, list[dict[str, Any]]],
    report: Report,
) -> None:
    for django_table, table in DJANGO_CONTENT_TABLES.items():
        source_count = await row_count(src, django_table)
        target_count = await row_count(tgt, table)
        report.counts[table] = (source_count, target_count)
        if source_count != target_count or target_count != len(data[table]):
            msg = f"Row count mismatch for {table}: source={source_count} target={target_count}"
            raise ScriptError(msg)

        columns = COLUMNS[table]
        stored = {
            r["id"]: r
            for r in await tgt.fetch(f"SELECT {', '.join(columns)} FROM {table}")  # noqa: S608
        }
        for expected in data[table]:
            actual = stored.get(expected["id"])
            if actual is None:
                msg = f"{table} id={expected['id']} missing after copy"
                raise ScriptError(msg)
            for c in columns:
                if _normalise(table, c, actual[c]) != _normalise(table, c, expected[c]):
                    msg = f"{table} id={expected['id']} column {c!r} differs after copy"
                    raise ScriptError(msg)
            for url_col in ("image_url", "cv_url"):
                if url_col in expected:
                    report.urls.append((table, expected["id"], expected[url_col]))

    # Sequences: the next id must be above every copied id.
    for table in NEW_TABLES:
        nxt = await tgt.fetchval(
            f"SELECT nextval(pg_get_serial_sequence('{table}', 'id'))",
        )
        max_id = await tgt.fetchval(f"SELECT coalesce(max(id), 0) FROM {table}")  # noqa: S608
        if nxt <= max_id:
            msg = f"Sequence for {table} not reset (next={nxt}, max={max_id})"
            raise ScriptError(msg)
        await tgt.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"{max(max_id, 1)}, {'true' if max_id else 'false'})",
        )


async def check_live(api_base: str, data: dict[str, list[dict[str, Any]]], report: Report) -> None:
    """Compare generated URLs with what the running Django API returns."""
    import httpx

    api_base = api_base.rstrip("/")
    async with httpx.AsyncClient(timeout=30) as client:
        profile = (await client.get(f"{api_base}/profile-data/")).raise_for_status().json()
        projects = (await client.get(f"{api_base}/projects/")).raise_for_status().json()
        rewards = (await client.get(f"{api_base}/rewards/")).raise_for_status().json()

    def compare(label: str, live: set[str], ours: set[str]) -> None:
        if live != ours:
            report.live_mismatches.append(
                f"{label}: only live={sorted(live - ours)} only new={sorted(ours - live)}",
            )

    first_profile = data["profiles"][:1]
    compare("profile.image_url", {profile["image_url"]}, {p["image_url"] for p in first_profile})
    compare("profile.cv_url", {profile["cv_url"]}, {p["cv_url"] for p in first_profile})
    compare(
        "projects.image_url", {p["image_url"] for p in projects}, {p["image_url"] for p in data["projects"]}
    )
    compare("rewards.image_url", {r["image_url"] for r in rewards}, {r["image_url"] for r in data["rewards"]})
    if report.live_mismatches:
        raise ScriptError(
            "Generated URLs differ from the live API:\n  " + "\n  ".join(report.live_mismatches)
        )


# --- main ----------------------------------------------------------------------


async def run(args: argparse.Namespace) -> Report:
    source_cfg = resolve(args.source_url or settings.database_url)
    target_cfg = resolve(args.target_url or settings.database_url)
    guard_production(source_cfg, args.confirm_host, "read the Django data")
    guard_production(target_cfg, args.confirm_host, "write the migrated data")

    if not settings.cloudinary_cloud_name:
        msg = "CLOUDINARY_CLOUD_NAME is required to build the image/CV URLs"
        raise ScriptError(msg)
    configure_cloudinary()

    print(f"-> source: {source_cfg.host}/{source_cfg.sqlalchemy_url.database}")
    print(f"-> target: {target_cfg.host}/{target_cfg.sqlalchemy_url.database}")

    same_db = source_cfg.asyncpg_dsn == target_cfg.asyncpg_dsn
    tgt = await connect(target_cfg)
    src = tgt if same_db else await connect(source_cfg)
    report = Report()
    try:
        async with tgt.transaction():
            src_tx = None
            if not same_db:
                src_tx = src.transaction(readonly=True, isolation="repeatable_read")
                await src_tx.start()
            try:
                await check_source(src)
                await check_target(tgt, replace=args.replace)
                data = await read_and_transform(src)
                await write(tgt, data)
                await verify(src, tgt, data, report)
                if args.check_live:
                    await check_live(args.check_live, data, report)
                if args.dry_run:
                    raise DryRunRollbackError
            finally:
                if src_tx is not None:
                    await src_tx.rollback()
    except DryRunRollbackError:
        print("\n-- dry run: everything checked out, all changes rolled back --")
    finally:
        await tgt.close()
        if src is not tgt:
            await src.close()
    return report


def print_report(report: Report, *, show_urls: bool) -> None:
    print("\nRows copied (source → target):")
    for table, (s, t) in report.counts.items():
        print(f"   {'✓' if s == t else '✗'} {table:<17} {s:>4} → {t}")
    print(f"   file URLs generated: {len(report.urls)}")
    if show_urls:
        for table, row_id, url in report.urls:
            print(f"     {table}#{row_id}: {url}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--source-url", help="Django database URL (default: DATABASE_URL)")
    parser.add_argument("--target-url", help="New schema database URL (default: DATABASE_URL)")
    parser.add_argument("--dry-run", action="store_true", help="Run every step and check, then roll back")
    parser.add_argument("--replace", action="store_true", help="Empty the NEW tables first if they hold data")
    parser.add_argument("--check-live", metavar="API_BASE", help="e.g. https://old-host/api — compare URLs")
    parser.add_argument("--show-urls", action="store_true", help="Print every generated file URL")
    parser.add_argument("--confirm-host", help="Required for any non-local database: its exact hostname")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = asyncio.run(run(args))
    except ScriptError as exc:
        print(f"\nERROR: {exc}\nNothing was written.", file=sys.stderr)
        return 1
    print_report(report, show_urls=args.show_urls)
    if not args.dry_run:
        print("\nDone. The Django tables were left untouched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
