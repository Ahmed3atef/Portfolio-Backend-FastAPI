"""Admin session authentication and CSRF protection.

- Session: Starlette's signed cookie (HttpOnly, SameSite=Strict, Secure in
  prod, scoped to the admin path). It holds only the user id, a fingerprint
  of the password hash (so changing the password kills old sessions), the
  login time, and the CSRF token.
- CSRF: a per-session random token required on every POST, plus an Origin
  check when the browser sends one.
"""

import secrets
import time
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select

from app.config import settings
from app.dependencies import DbSession
from app.models import User
from app.services.security import password_fingerprint

SESSION_USER = "uid"
SESSION_FINGERPRINT = "pwd"
SESSION_LOGIN_AT = "login_at"
SESSION_CSRF = "csrf"
SESSION_FLASH = "flash"

ABSOLUTE_SESSION_LIFETIME = 24 * 60 * 60


class LoginRequiredError(Exception):
    def __init__(self, next_path: str) -> None:
        self.next_path = next_path


# --- CSRF --------------------------------------------------------------------


def get_csrf_token(request: Request) -> str:
    token = request.session.get(SESSION_CSRF)
    if not token:
        token = secrets.token_urlsafe(32)
        request.session[SESSION_CSRF] = token
    return token


def _origin_ok(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin or origin == "null":
        # Missing: older browsers / same-origin navigations. The token still
        # protects us. A literal "null" origin is rejected below.
        return origin is None
    parsed = urlsplit(origin)
    return parsed.netloc == request.headers.get("host", request.url.netloc)


async def verify_csrf(request: Request) -> None:
    form = await request.form()
    sent = form.get("csrf_token")
    expected = request.session.get(SESSION_CSRF)
    if (
        not isinstance(sent, str)
        or not expected
        or not secrets.compare_digest(sent, expected)
        or not _origin_ok(request)
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Security check failed (CSRF). Reload the page and try again.",
        )


CsrfProtected = Depends(verify_csrf)


# --- Session -----------------------------------------------------------------


def start_session(request: Request, user: User) -> None:
    # Start from an empty session so nothing from before login carries over.
    request.session.clear()
    request.session[SESSION_USER] = user.id
    request.session[SESSION_FINGERPRINT] = password_fingerprint(user.password_hash)
    request.session[SESSION_LOGIN_AT] = int(time.time())
    request.session[SESSION_CSRF] = secrets.token_urlsafe(32)


def end_session(request: Request) -> None:
    request.session.clear()


def refresh_fingerprint(request: Request, user: User) -> None:
    """Keep the current session valid after the admin changes their own password."""
    request.session[SESSION_FINGERPRINT] = password_fingerprint(user.password_hash)


def flash(request: Request, message: str, category: str = "success") -> None:
    messages = request.session.get(SESSION_FLASH, [])
    messages.append([category, message])
    request.session[SESSION_FLASH] = messages[-5:]


def pop_flashes(request: Request) -> list[list[str]]:
    return request.session.pop(SESSION_FLASH, [])


async def get_current_admin(request: Request, db: DbSession) -> User:
    user_id = request.session.get(SESSION_USER)
    login_at = request.session.get(SESSION_LOGIN_AT, 0)
    next_path = request.url.path

    if not isinstance(user_id, int) or time.time() - login_at > ABSOLUTE_SESSION_LIFETIME:
        end_session(request)
        raise LoginRequiredError(next_path)

    user = (await db.scalars(select(User).where(User.id == user_id))).first()
    if (
        user is None
        or not user.is_active
        or not user.is_admin
        or not secrets.compare_digest(
            request.session.get(SESSION_FINGERPRINT, ""),
            password_fingerprint(user.password_hash),
        )
    ):
        end_session(request)
        raise LoginRequiredError(next_path)
    return user


CurrentAdmin = Annotated[User, Depends(get_current_admin)]


def safe_next_path(candidate: str | None) -> str:
    """Only allow redirects back into the admin (no open redirects)."""
    default = settings.admin_path + "/"
    if not candidate:
        return default
    parsed = urlsplit(candidate)
    if (
        parsed.scheme
        or parsed.netloc
        or not candidate.startswith(settings.admin_path + "/")
        or candidate.startswith("//")
        or "\\" in candidate
    ):
        return default
    return candidate
