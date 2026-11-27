"""Password hashing: argon2 for new hashes, plus read-only support for Django's
``pbkdf2_sha256`` hashes so existing admin passwords keep working. Django
hashes get upgraded to argon2 on the next successful login."""

import base64
import hashlib
import hmac

from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

_password_hash = PasswordHash((Argon2Hasher(),))

# Verifying against this when the user doesn't exist keeps response time
# the same, so attackers can't probe which emails are registered.
_DUMMY_HASH = _password_hash.hash("dummy-password-for-timing-equalisation")

_DJANGO_PBKDF2_PREFIX = "pbkdf2_sha256$"
_DJANGO_MAX_ITERATIONS = 10_000_000


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def _verify_django_pbkdf2(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations_str, salt, expected_b64 = encoded.split("$", 3)
        iterations = int(iterations_str)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256" or not 0 < iterations <= _DJANGO_MAX_ITERATIONS:
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        salt.encode(),
        iterations,
    )
    computed_b64 = base64.b64encode(digest).decode("ascii").strip()
    return hmac.compare_digest(computed_b64, expected_b64)


def verify_password(password: str, stored_hash: str) -> tuple[bool, str | None]:
    """Return ``(is_valid, new_hash_or_None)``.

    ``new_hash`` is set when the stored hash should be replaced: it's a legacy
    Django hash, or the argon2 parameters changed.
    """
    if stored_hash.startswith(_DJANGO_PBKDF2_PREFIX):
        if _verify_django_pbkdf2(password, stored_hash):
            return True, hash_password(password)
        return False, None
    try:
        return _password_hash.verify_and_update(password, stored_hash)
    except Exception:  # noqa: BLE001 - malformed/unknown hash means "invalid"
        return False, None


def burn_dummy_verify(password: str) -> None:
    _password_hash.verify(password, _DUMMY_HASH)


def password_fingerprint(stored_hash: str) -> str:
    """Short digest stored in the session. When the password changes, existing
    sessions stop matching and get invalidated."""
    return hashlib.sha256(stored_hash.encode()).hexdigest()[:24]
