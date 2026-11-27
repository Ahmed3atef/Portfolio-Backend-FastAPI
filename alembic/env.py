import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401  (registers every model on Base.metadata)
from alembic import context
from app.config import settings
from app.database import Base
from app.db_url import parse_database_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Same URL normalisation as the app (asyncpg + Neon SSL/pooler handling).
# The engine is built directly rather than through alembic.ini, so passwords
# containing '%' don't need escaping.
# Tests can point Alembic at a scratch database via config.attributes.
db = (
    parse_database_url(config.attributes["database_url"])
    if "database_url" in config.attributes
    else settings.database
)


def include_name(name: str | None, type_: str, _parent_names: dict) -> bool:
    """Only manage tables the app's models define.

    Tables Alembic doesn't own (the old Django tables, until
    scripts/drop_django_tables.py removes them) are ignored, so autogenerate
    can never emit DROP TABLE for them.
    """
    if type_ == "table":
        return name in target_metadata.tables
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=db.sqlalchemy_url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_name=include_name,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_name=include_name,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = create_async_engine(
        db.sqlalchemy_url,
        connect_args=db.connect_args,
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
