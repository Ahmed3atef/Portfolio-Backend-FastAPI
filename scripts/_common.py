"""Helpers shared by the maintenance scripts."""

import sys

import asyncpg

from app.db_url import DatabaseConfig, is_production_host, parse_database_url

# Old Django tables that hold portfolio content → new table names.
DJANGO_CONTENT_TABLES = {
    "core_user": "users",
    "home_profile": "profiles",
    "home_skillcategory": "skill_categories",
    "home_skill": "skills",
    "home_experience": "experiences",
    "home_project": "projects",
    "home_reward": "rewards",
}
NEW_TABLES = tuple(DJANGO_CONTENT_TABLES.values())


class ScriptError(Exception):
    """A failed precondition. Printed without a traceback."""


def resolve(url: str) -> DatabaseConfig:
    return parse_database_url(url)


def guard_production(cfg: DatabaseConfig, confirm_host: str | None, action: str) -> None:
    """Refuse to touch a non-local database unless its host is typed back exactly."""
    if not is_production_host(cfg.host):
        return
    if confirm_host != cfg.host:
        msg = (
            f"Refusing to {action} on non-local database host '{cfg.host}'.\n"
            f"If you really mean it, re-run with: --confirm-host {cfg.host}"
        )
        raise ScriptError(msg)
    print(f"!! Running against NON-LOCAL database {cfg.host} (confirmed).", file=sys.stderr)


async def connect(cfg: DatabaseConfig) -> asyncpg.Connection:
    return await asyncpg.connect(cfg.asyncpg_dsn, **cfg.asyncpg_connect_kwargs)


async def existing_tables(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'",
    )
    return {r["table_name"] for r in rows}


async def row_count(conn: asyncpg.Connection, table: str) -> int:
    # Table names come from the fixed constants above, never from user input.
    return await conn.fetchval(f'SELECT count(*) FROM "{table}"')  # noqa: S608
