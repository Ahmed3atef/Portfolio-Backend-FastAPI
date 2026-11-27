import base64
import hashlib

import pytest

from app.db_url import is_production_host, parse_database_url
from app.services.security import hash_password, password_fingerprint, verify_password
from app.services.storage import ResourceType, build_url


def django_hash(password: str, salt: str = "s0m3salt", iterations: int = 1000) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${base64.b64encode(digest).decode()}"


def test_argon2_roundtrip():
    stored = hash_password("s3cret-password!")
    assert stored.startswith("$argon2id$")
    assert verify_password("s3cret-password!", stored) == (True, None)
    assert verify_password("wrong", stored)[0] is False


def test_django_hash_verifies_and_requests_upgrade():
    stored = django_hash("legacy-pass")
    ok, new_hash = verify_password("legacy-pass", stored)
    assert ok is True
    assert new_hash is not None and new_hash.startswith("$argon2id$")
    assert verify_password("legacy-pass", new_hash) == (True, None)


def test_django_hash_wrong_password_and_garbage():
    assert verify_password("nope", django_hash("legacy-pass")) == (False, None)
    assert verify_password("x", "pbkdf2_sha256$notanumber$salt$hash") == (False, None)
    assert verify_password("x", "pbkdf2_sha256$99999999999$salt$hash") == (False, None)
    assert verify_password("x", "totally-not-a-hash") == (False, None)
    assert verify_password("x", "") == (False, None)


def test_fingerprint_changes_with_hash():
    assert password_fingerprint("a") != password_fingerprint("b")


def test_neon_pooler_url_is_normalised():
    cfg = parse_database_url(
        "postgresql://u:p%40ss@ep-cool-1-pooler.eu-central-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require",
    )
    assert cfg.sqlalchemy_url.drivername == "postgresql+asyncpg"
    assert dict(cfg.sqlalchemy_url.query) == {}
    assert cfg.sqlalchemy_url.password == "p@ss"
    assert cfg.connect_args["ssl"] == "require"
    assert cfg.connect_args["statement_cache_size"] == 0
    assert cfg.connect_args["prepared_statement_cache_size"] == 0
    assert cfg.uses_pooler
    assert "prepared_statement_cache_size" not in cfg.asyncpg_connect_kwargs
    assert cfg.asyncpg_dsn.startswith("postgresql://u:p%40ss@")
    assert is_production_host(cfg.host)


def test_direct_local_url():
    cfg = parse_database_url("postgresql+psycopg://postgres:postgres@localhost:5432/db")
    assert cfg.sqlalchemy_url.drivername == "postgresql+asyncpg"
    assert cfg.connect_args == {}
    assert not is_production_host(cfg.host)


def test_non_postgres_rejected():
    with pytest.raises(ValueError, match="PostgreSQL"):
        parse_database_url("sqlite:///db.sqlite3")


def test_cloudinary_urls_match_django_cloudinary_storage_format():
    # django-cloudinary-storage stored the public_id and built URLs with the same
    # SDK call; names containing "/" get the default "v1" version segment.
    assert (
        build_url("media/profile/images/profile-image_xeny7d", ResourceType.IMAGE)
        == "https://res.cloudinary.com/demo-cloud/image/upload/v1/media/profile/images/profile-image_xeny7d"
    )
    assert (
        build_url("media/cv_files/resume_d4vvb1.pdf", ResourceType.RAW)
        == "https://res.cloudinary.com/demo-cloud/raw/upload/v1/media/cv_files/resume_d4vvb1.pdf"
    )
