import logging
import platform
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.admin.auth import LoginRequiredError
from app.admin.router import router as admin_router
from app.api.contact import router as contact_router
from app.api.content import router as content_router
from app.config import settings
from app.database import engine
from app.dependencies import DbSession
from app.paths import STATIC_DIR
from app.services.storage import configure_cloudinary
from app.templating import templates

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s %(name)s: %(message)s",
    datefmt="%d/%b/%Y %H:%M:%S",
)
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_cloudinary()
    yield
    await engine.dispose()


app = FastAPI(
    title="Portfolio API",
    version="2.0.0",
    description=(
        "All the APIs the portfolio frontend uses. Note: `/api/profile-data/` returns only the first profile."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# --- Middleware (last added = outermost) ----------------------------------------

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key.get_secret_value(),
    session_cookie="portfolio_admin",
    max_age=settings.session_max_age_seconds,  # cookie is re-sent on every response → idle timeout
    path=settings.admin_path,
    same_site="strict",
    https_only=not settings.debug,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
    allow_credentials=False,
    max_age=600,
)
if settings.allowed_hosts != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

# Swagger UI / ReDoc load their assets from a CDN and use inline scripts, so
# they get no CSP. Every other HTML page gets a strict one.
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")
_CSP = "; ".join(
    [
        "default-src 'self'",
        "img-src 'self' data: blob: https://res.cloudinary.com",
        "style-src 'self'",
        "font-src 'self'",
        "script-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")

    path = request.url.path
    if headers.get("content-type", "").startswith("text/html") and not path.startswith(_DOCS_PATHS):
        headers.setdefault("Content-Security-Policy", _CSP)
    if path.startswith(settings.admin_path):
        headers["Cache-Control"] = "no-store"
        headers["X-Robots-Tag"] = "noindex, nofollow"
    if request.url.hostname not in ("localhost", "127.0.0.1", "test") and not settings.debug:
        headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
    return response


# --- Routes -------------------------------------------------------------------------

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(content_router, prefix="/api")
app.include_router(contact_router, prefix="/api")
app.include_router(admin_router)


@app.get("/", include_in_schema=False)
async def landing_page(request: Request, db: DbSession):
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        logger.exception("Landing page database check failed")
        db_ok = False
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "db_ok": db_ok,
            "version": app.version,
            "python_version": platform.python_version(),
        },
    )


@app.get(settings.admin_path, include_in_schema=False)
async def admin_root():
    return RedirectResponse(settings.admin_path + "/", status_code=status.HTTP_308_PERMANENT_REDIRECT)


# Old drf-yasg doc URLs keep working.
@app.get("/swagger/", include_in_schema=False)
@app.get("/swagger", include_in_schema=False)
async def legacy_swagger():
    return RedirectResponse("/docs", status_code=status.HTTP_308_PERMANENT_REDIRECT)


@app.get("/swagger.json", include_in_schema=False)
async def legacy_swagger_json():
    return RedirectResponse("/openapi.json", status_code=status.HTTP_308_PERMANENT_REDIRECT)


@app.get("/health", tags=["health"])
async def health_check(db: DbSession):
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("Health check failed")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable") from exc
    return {"status": "healthy"}


# --- Error handling: JSON for the API, HTML pages for everything else ----------


def _wants_json(request: Request) -> bool:
    path = request.url.path
    return path.startswith(("/api", "/health", *_DOCS_PATHS))


@app.exception_handler(LoginRequiredError)
async def login_required_handler(_request: Request, exc: LoginRequiredError):
    from urllib.parse import quote

    return RedirectResponse(
        f"{settings.admin_path}/login?next={quote(exc.next_path)}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@app.exception_handler(StarletteHTTPException)
async def html_http_exception_handler(request: Request, exc: StarletteHTTPException):
    if _wants_json(request):
        return await http_exception_handler(request, exc)
    return templates.TemplateResponse(
        request,
        "error.html",
        {"status_code": exc.status_code, "message": exc.detail or "Something went wrong."},
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def html_validation_exception_handler(request: Request, exc: RequestValidationError):
    if _wants_json(request):
        return await request_validation_exception_handler(request, exc)
    return templates.TemplateResponse(
        request,
        "error.html",
        {
            "status_code": status.HTTP_422_UNPROCESSABLE_CONTENT,
            "message": "Invalid request. Please check your input and try again.",
        },
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )
