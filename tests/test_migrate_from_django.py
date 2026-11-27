"""Tests for scripts/migrate_from_django.py and scripts/drop_django_tables.py.

They run against a scratch LOCAL database holding a replica of the Django schema.
These tests are synchronous because the scripts (and Alembic) call asyncio.run().
"""

import asyncio
import json
import os
from pathlib import Path

import asyncpg
import pytest
from alembic.config import Config

from alembic import command
from app.db_url import is_production_host, parse_database_url
from scripts import drop_django_tables, migrate_from_django

URL = os.environ.get(
    "TEST_MIGRATE_DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/portfolio_migrate_test",
)
CFG = parse_database_url(URL)
assert not is_production_host(CFG.host)

FIXTURES = Path(__file__).parent / "fixtures"


async def _sql(*statements: str) -> None:
    conn = await asyncpg.connect(CFG.asyncpg_dsn)
    try:
        for statement in statements:
            await conn.execute(statement)
    finally:
        await conn.close()


async def _fetch(query: str) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(CFG.asyncpg_dsn)
    try:
        return await conn.fetch(query)
    finally:
        await conn.close()


def fetch(query: str) -> list[asyncpg.Record]:
    return asyncio.run(_fetch(query))


def alembic_upgrade() -> None:
    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = URL
    command.upgrade(cfg, "head")


@pytest.fixture
def django_db():
    """Fresh database: Django schema + sample data + new schema at Alembic head."""
    asyncio.run(
        _sql(
            "DROP SCHEMA public CASCADE",
            "CREATE SCHEMA public",
            (FIXTURES / "django_schema.sql").read_text(),
            (FIXTURES / "django_data.sql").read_text(),
        ),
    )
    alembic_upgrade()


def migrate(*extra: str) -> int:
    return migrate_from_django.main(["--source-url", URL, "--target-url", URL, *extra])


def test_copies_everything_with_ids_and_urls(django_db, capsys):
    assert migrate() == 0

    users = {r["id"]: r for r in fetch("SELECT * FROM users")}
    assert sorted(users) == [1, 2, 5]
    assert users[1]["email"] == "ahmed@example.com"
    assert users[1]["password_hash"].startswith("pbkdf2_sha256$")
    assert users[1]["is_admin"] is True
    assert users[2]["is_admin"] is False
    assert users[5]["is_admin"] is True and users[5]["is_active"] is False  # staff → admin, still inactive
    assert str(users[1]["created_at"]).startswith("2025-11-22")

    profile = fetch("SELECT * FROM profiles")[0]
    assert profile["image_url"] == (
        "https://res.cloudinary.com/demo-cloud/image/upload/v1/media/profile/images/profile-image_xeny7d"
    )
    assert profile["image_public_id"] == "media/profile/images/profile-image_xeny7d"
    assert profile["cv_url"] == (
        "https://res.cloudinary.com/demo-cloud/raw/upload/v1/media/cv_files/resume-backend-24-3-2026_d4vvb1.pdf"
    )
    assert profile["description"] == "Builds APIs & things <safely>."

    projects = {r["id"]: r for r in fetch("SELECT * FROM projects")}
    assert projects[12]["demo_link"] is None
    # Names saved without the media/ prefix get it, like Django's _prepend_prefix
    assert projects[12]["image_public_id"] == "media/project/images/no_prefix_abc123"

    skills = fetch("SELECT id, category_id, name FROM skills ORDER BY id")
    assert [(r["id"], r["category_id"], r["name"]) for r in skills] == [
        (1, 1, "Python"), (2, 1, "Go"), (7, 3, "Django"), (9, 3, "FastAPI"),
    ]  # fmt: skip

    exp = {r["id"]: r for r in fetch("SELECT * FROM experiences")}
    assert json.loads(exp[1]["tasks"]) == ["Designed services.", "Cut latency by 40%."]

    out = capsys.readouterr().out
    assert "Django tables were left untouched" in out


def test_sequences_continue_after_copied_ids(django_db):
    assert migrate() == 0
    new_ids = fetch(
        "INSERT INTO projects (title, description, image_url, source_link) "
        "VALUES ('n', 'd', 'u', 's') RETURNING id",
    )
    assert new_ids[0]["id"] == 13
    new_user = fetch(
        "INSERT INTO users (email, password_hash, first_name, last_name, is_active, is_admin) "
        "VALUES ('z@z.z', 'x', '', '', true, false) RETURNING id",
    )
    assert new_user[0]["id"] == 6


def test_django_tables_untouched(django_db):
    before = fetch("SELECT * FROM home_project ORDER BY id")
    assert migrate() == 0
    assert fetch("SELECT * FROM home_project ORDER BY id") == before
    assert fetch("SELECT count(*) AS n FROM django_session")[0]["n"] == 1


def test_dry_run_writes_nothing(django_db, capsys):
    assert migrate("--dry-run") == 0
    assert fetch("SELECT count(*) AS n FROM users")[0]["n"] == 0
    assert "dry run" in capsys.readouterr().out


def test_second_run_refused_without_replace(django_db, capsys):
    assert migrate() == 0
    assert migrate() == 1
    assert "already contain data" in capsys.readouterr().err
    assert migrate("--replace") == 0
    assert fetch("SELECT count(*) AS n FROM users")[0]["n"] == 3


def test_failure_mid_copy_rolls_back_everything(django_db, monkeypatch, capsys):
    async def boom(*_args, **_kwargs):
        raise migrate_from_django.ScriptError("simulated failure during verification")

    monkeypatch.setattr(migrate_from_django, "verify", boom)
    assert migrate() == 1
    for table in ("users", "profiles", "skills", "projects"):
        assert fetch(f"SELECT count(*) AS n FROM {table}")[0]["n"] == 0  # noqa: S608
    assert "Nothing was written" in capsys.readouterr().err


def test_refuses_without_alembic_schema(capsys):
    asyncio.run(
        _sql(
            "DROP SCHEMA public CASCADE",
            "CREATE SCHEMA public",
            (FIXTURES / "django_schema.sql").read_text(),
        ),
    )
    assert migrate() == 1
    assert "alembic upgrade head" in capsys.readouterr().err


def test_refuses_non_local_database_without_confirmation(capsys):
    remote = "postgresql://u:p@ep-x-pooler.eu.aws.neon.tech/db?sslmode=require"
    assert migrate_from_django.main(["--source-url", remote, "--target-url", remote]) == 1
    err = capsys.readouterr().err
    assert "Refusing" in err
    assert "--confirm-host ep-x-pooler.eu.aws.neon.tech" in err


# --- drop_django_tables -------------------------------------------------------------


def _tables() -> set[str]:
    rows = fetch("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    return {r["table_name"] for r in rows}


def test_drop_refused_before_copy(django_db, capsys):
    assert drop_django_tables.main(["--database-url", URL, "--confirm", "--skip-backup"]) == 1
    assert "Run migrate_from_django.py first" in capsys.readouterr().err
    assert "home_project" in _tables()


def test_drop_lists_without_confirm(django_db, capsys):
    assert migrate() == 0
    assert drop_django_tables.main(["--database-url", URL]) == 0
    out = capsys.readouterr().out
    assert "- silk_request" in out
    assert "Nothing dropped" in out
    assert "home_project" in _tables()


def test_drop_after_copy_keeps_new_tables(django_db):
    assert migrate() == 0
    assert drop_django_tables.main(["--database-url", URL, "--confirm", "--skip-backup"]) == 0
    assert _tables() == {
        "alembic_version", "users", "profiles", "skill_categories", "skills",
        "experiences", "projects", "rewards",
    }  # fmt: skip
    assert fetch("SELECT count(*) AS n FROM projects")[0]["n"] == 2


def test_alembic_check_clean_after_migration(django_db):
    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = URL
    command.check(cfg)  # raises if the DB schema differs from the models
