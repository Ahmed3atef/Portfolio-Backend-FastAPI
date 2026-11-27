"""Turn a libpq-style DATABASE_URL (as Neon hands it out) into asyncpg settings.

Neon connection strings look like
``postgresql://user:pass@ep-xxx-pooler.region.aws.neon.tech/db?sslmode=require&channel_binding=require``.
asyncpg rejects the libpq-only query params, so we strip them and translate
``sslmode`` into asyncpg's ``ssl`` argument. The PgBouncer pooler endpoint
(``-pooler`` host) runs in transaction mode, which breaks asyncpg's
prepared-statement cache, so the cache is turned off for that host.
"""

from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from sqlalchemy.engine import URL, make_url

# Query params that only libpq understands. asyncpg errors on them.
_LIBPQ_ONLY_PARAMS = frozenset(
    {
        "sslmode",
        "channel_binding",
        "sslrootcert",
        "sslcert",
        "sslkey",
        "sslcrl",
        "target_session_attrs",
        "gssencmode",
    },
)

_ASYNCPG_SSL_MODES = frozenset(
    {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"},
)


def _unique_statement_name() -> str:
    return f"__asyncpg_{uuid4().hex}__"


@dataclass(frozen=True)
class DatabaseConfig:
    sqlalchemy_url: URL
    connect_args: dict[str, Any] = field(default_factory=dict)
    uses_pooler: bool = False

    @property
    def host(self) -> str:
        return self.sqlalchemy_url.host or ""

    @property
    def asyncpg_dsn(self) -> str:
        """Plain DSN for raw ``asyncpg.connect`` (used by the scripts)."""
        return self.sqlalchemy_url.set(drivername="postgresql").render_as_string(
            hide_password=False,
        )

    @property
    def asyncpg_connect_kwargs(self) -> dict[str, Any]:
        """``connect_args`` minus the SQLAlchemy-only keys, for raw asyncpg."""
        kwargs = dict(self.connect_args)
        kwargs.pop("prepared_statement_cache_size", None)
        kwargs.pop("prepared_statement_name_func", None)
        return kwargs


def parse_database_url(raw_url: str) -> DatabaseConfig:
    url = make_url(raw_url)

    if url.get_backend_name() != "postgresql":
        msg = f"Only PostgreSQL is supported, got '{url.get_backend_name()}'"
        raise ValueError(msg)

    query = dict(url.query)
    sslmode = query.get("sslmode")
    for param in _LIBPQ_ONLY_PARAMS:
        query.pop(param, None)

    url = url.set(drivername="postgresql+asyncpg", query=query)

    connect_args: dict[str, Any] = {}
    if isinstance(sslmode, str) and sslmode in _ASYNCPG_SSL_MODES:
        connect_args["ssl"] = sslmode

    uses_pooler = "-pooler" in (url.host or "")
    if uses_pooler:
        connect_args |= {
            "statement_cache_size": 0,
            "prepared_statement_cache_size": 0,
            "prepared_statement_name_func": _unique_statement_name,
        }

    return DatabaseConfig(
        sqlalchemy_url=url,
        connect_args=connect_args,
        uses_pooler=uses_pooler,
    )


def is_production_host(host: str) -> bool:
    """Anything that isn't a local database counts as production."""
    return host not in {"", "localhost", "127.0.0.1", "::1", "postgres", "db"}
