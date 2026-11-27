"""Server-rendered admin panel (replaces the Django Admin)."""

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData

from app.admin.auth import (
    CsrfProtected,
    CurrentAdmin,
    end_session,
    flash,
    get_csrf_token,
    pop_flashes,
    refresh_fingerprint,
    safe_next_path,
    start_session,
)
from app.admin.resources import RESOURCES, FileField, Kind, Resource
from app.admin.uploads import UploadError, has_file, read_limited, validate_image, validate_pdf
from app.config import settings
from app.dependencies import DbSession
from app.models import Profile, Skill, SkillCategory, User
from app.services.rate_limit import RateLimiter, client_ip
from app.services.security import burn_dummy_verify, hash_password, verify_password
from app.services.storage import StorageDep, StoredFile
from app.templating import templates

logger = logging.getLogger(__name__)

router = APIRouter(prefix=settings.admin_path, include_in_schema=False)

login_limiter = RateLimiter(
    limit=settings.login_rate_limit,
    window_seconds=settings.login_rate_window_seconds,
)

FORM_ERROR = "__all__"


def _render(
    request: Request,
    template: str,
    context: dict[str, Any] | None = None,
    *,
    user: User | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    base = {
        "csrf_token": get_csrf_token(request),
        "flashes": pop_flashes(request),
        "resources": list(RESOURCES.values()),
        "current_user": user,
    }
    return templates.TemplateResponse(
        request,
        template,
        base | (context or {}),
        status_code=status_code,
    )


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)


def _get_resource(slug: str) -> Resource:
    resource = RESOURCES.get(slug)
    if resource is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Page not found")
    return resource


async def _get_object(db: DbSession, resource: Resource, item_id: int) -> Any:
    stmt = (
        select(resource.model).options(*resource.load_options).where(resource.model.id == item_id)  # type: ignore[attr-defined]
    )
    obj = (await db.scalars(stmt)).first()
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"{resource.singular} not found")
    return obj


# --- Auth --------------------------------------------------------------------


@router.get("/login")
async def login_page(request: Request, next: str | None = None):  # noqa: A002
    return _render(request, "admin/login.html", {"next": safe_next_path(next)})


@router.post("/login", dependencies=[CsrfProtected])
async def login(
    request: Request,
    db: DbSession,
    email: Annotated[str, Form(max_length=254)],
    password: Annotated[str, Form(max_length=128)],
    next: Annotated[str | None, Form(max_length=500)] = None,  # noqa: A002
):
    next_path = safe_next_path(next)
    email = email.strip()
    ip_key, email_key = f"ip:{client_ip(request)}", f"email:{email.lower()}"

    if login_limiter.is_limited(ip_key) or login_limiter.is_limited(email_key):
        wait = max(login_limiter.retry_after(ip_key), login_limiter.retry_after(email_key))
        return _render(
            request,
            "admin/login.html",
            {"next": next_path, "error": f"Too many attempts. Try again in {wait} seconds."},
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    user = (await db.scalars(select(User).where(func.lower(User.email) == email.lower()))).first()
    new_hash: str | None = None
    if user is None:
        await run_in_threadpool(burn_dummy_verify, password)
        valid = False
    else:
        valid, new_hash = await run_in_threadpool(verify_password, password, user.password_hash)

    if not valid or user is None or not user.is_active or not user.is_admin:
        login_limiter.hit(ip_key)
        login_limiter.hit(email_key)
        logger.warning("Failed admin login for %r from %s", email, ip_key)
        return _render(
            request,
            "admin/login.html",
            {"next": next_path, "error": "Invalid email or password.", "email": email},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    login_limiter.reset(email_key)
    if new_hash:
        user.password_hash = new_hash  # upgrade legacy Django / outdated hashes
    user.last_login = datetime.now(UTC)
    await db.commit()

    start_session(request, user)
    logger.info("Admin %s logged in", user.email)
    return _redirect(next_path)


@router.post("/logout", dependencies=[CsrfProtected])
async def logout(request: Request):
    end_session(request)
    return _redirect(f"{settings.admin_path}/login")


# --- Dashboard ---------------------------------------------------------------


@router.get("/")
async def dashboard(request: Request, db: DbSession, admin: CurrentAdmin):
    counts = {}
    for resource in RESOURCES.values():
        counts[resource.slug] = await db.scalar(
            select(func.count()).select_from(resource.model),
        )
    return _render(request, "admin/dashboard.html", {"counts": counts}, user=admin)


# --- Generic CRUD ------------------------------------------------------------


@router.get("/{slug}/")
async def list_items(slug: str, request: Request, db: DbSession, admin: CurrentAdmin):
    resource = _get_resource(slug)
    stmt = select(resource.model).options(*resource.load_options).order_by(*resource.order_by)
    items = (await db.scalars(stmt)).all()
    return _render(
        request,
        "admin/list.html",
        {"resource": resource, "items": items},
        user=admin,
    )


@router.get("/{slug}/new")
async def new_item_page(slug: str, request: Request, db: DbSession, admin: CurrentAdmin):
    resource = _get_resource(slug)
    defaults = {"is_active": True} if resource.model is User else {}
    return await _render_form(request, db, resource, admin, obj=None, values=defaults)


@router.post("/{slug}/new", dependencies=[CsrfProtected])
async def create_item(
    slug: str,
    request: Request,
    db: DbSession,
    storage: StorageDep,
    admin: CurrentAdmin,
):
    resource = _get_resource(slug)
    return await _save(request, db, storage, resource, admin, obj=None)


@router.get("/{slug}/{item_id}/edit")
async def edit_item_page(
    slug: str,
    item_id: int,
    request: Request,
    db: DbSession,
    admin: CurrentAdmin,
):
    resource = _get_resource(slug)
    obj = await _get_object(db, resource, item_id)
    return await _render_form(request, db, resource, admin, obj=obj, values=_values_from(resource, obj))


@router.post("/{slug}/{item_id}/edit", dependencies=[CsrfProtected])
async def update_item(
    slug: str,
    item_id: int,
    request: Request,
    db: DbSession,
    storage: StorageDep,
    admin: CurrentAdmin,
):
    resource = _get_resource(slug)
    obj = await _get_object(db, resource, item_id)
    return await _save(request, db, storage, resource, admin, obj=obj)


@router.get("/{slug}/{item_id}/delete")
async def delete_item_page(
    slug: str,
    item_id: int,
    request: Request,
    db: DbSession,
    admin: CurrentAdmin,
):
    resource = _get_resource(slug)
    obj = await _get_object(db, resource, item_id)
    return _render(
        request,
        "admin/confirm_delete.html",
        {"resource": resource, "obj": obj},
        user=admin,
    )


@router.post("/{slug}/{item_id}/delete", dependencies=[CsrfProtected])
async def delete_item(
    slug: str,
    item_id: int,
    request: Request,
    db: DbSession,
    storage: StorageDep,
    admin: CurrentAdmin,
):
    resource = _get_resource(slug)
    obj = await _get_object(db, resource, item_id)

    if resource.model is User and obj.id == admin.id:
        flash(request, "You can't delete your own account.", "error")
        return _redirect(f"{settings.admin_path}/{slug}/")

    # Files of a deleted profile (cascade from user) are cleaned up as well.
    files_to_delete = _stored_files(resource, obj)
    if resource.model is User:
        profile = (await db.scalars(select(Profile).where(Profile.user_id == obj.id))).first()
        if profile is not None:
            files_to_delete += _stored_files(RESOURCES["profiles"], profile)

    label = str(obj)
    await db.delete(obj)
    await db.commit()
    await _delete_files(storage, files_to_delete)

    flash(request, f"{resource.singular} “{label}” was deleted.")
    return _redirect(f"{settings.admin_path}/{slug}/")


# --- Form helpers ------------------------------------------------------------


async def _render_form(
    request: Request,
    db: DbSession,
    resource: Resource,
    admin: User,
    *,
    obj: Any | None,
    values: dict[str, Any],
    errors: dict[str, str] | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    users: list[User] = []
    if any(f.kind is Kind.USER for f in resource.fields):
        users = list((await db.scalars(select(User).order_by(User.email))).all())
    return _render(
        request,
        "admin/form.html",
        {
            "resource": resource,
            "obj": obj,
            "values": values,
            "errors": errors or {},
            "users": users,
            "Kind": Kind,
        },
        user=admin,
        status_code=status_code,
    )


def _values_from(resource: Resource, obj: Any) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for field in resource.fields:
        if field.kind in (Kind.IMAGE, Kind.PDF, Kind.PASSWORD):
            continue
        if field.name == "skills":
            values["skills"] = "\n".join(obj.items)
            continue
        value = getattr(obj, field.name)
        if field.kind is Kind.LINES:
            value = "\n".join(value or [])
        values[field.name] = value
    return values


def _raw_values(resource: Resource, form: FormData) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for field in resource.fields:
        if field.kind in (Kind.IMAGE, Kind.PDF):
            continue
        if field.kind is Kind.BOOL:
            data[field.name] = field.name in form
            continue
        value = form.get(field.name)
        data[field.name] = value if isinstance(value, str) else ""
    return data


def _pydantic_errors(exc: ValidationError) -> dict[str, str]:
    errors: dict[str, str] = {}
    for err in exc.errors():
        key = str(err["loc"][0]) if err["loc"] else FORM_ERROR
        message = err["msg"].removeprefix("Value error, ")
        errors.setdefault(key, message)
    return errors


async def _check_business_rules(
    db: DbSession,
    resource: Resource,
    admin: User,
    obj: Any | None,
    validated: Any,
    errors: dict[str, str],
) -> None:
    if resource.model is User:
        email_taken = await db.scalar(
            select(func.count())
            .select_from(User)
            .where(func.lower(User.email) == str(validated.email).lower())
            .where(User.id != (obj.id if obj else -1)),
        )
        if email_taken:
            errors["email"] = "A user with this email already exists."
        if obj is None and not validated.password:
            errors["password"] = "A password is required for new users."
        if obj is not None and obj.id == admin.id and not (validated.is_active and validated.is_admin):
            errors["is_admin"] = "You can't remove your own admin access or deactivate yourself."

    if resource.model is Profile:
        if await db.get(User, validated.user_id) is None:
            errors["user_id"] = "Select a valid user."
        else:
            other = await db.scalar(
                select(func.count())
                .select_from(Profile)
                .where(Profile.user_id == validated.user_id)
                .where(Profile.id != (obj.id if obj else -1)),
            )
            if other:
                errors["user_id"] = "This user already has a profile."


async def _read_uploads(
    resource: Resource,
    form: FormData,
    obj: Any | None,
    errors: dict[str, str],
) -> dict[str, bytes]:
    pending: dict[str, bytes] = {}
    for name, file_field in resource.files.items():
        upload = form.get(name)
        if not has_file(upload):
            if obj is None:
                errors[name] = "This file is required."
            continue
        try:
            if file_field.extension == ".pdf":
                data = await read_limited(upload, settings.max_cv_bytes)  # type: ignore[arg-type]
                validate_pdf(upload.filename or "", data)  # type: ignore[union-attr]
            else:
                data = await read_limited(upload, settings.max_image_bytes)  # type: ignore[arg-type]
                await run_in_threadpool(validate_image, data)
        except UploadError as exc:
            errors[name] = str(exc)
            continue
        pending[name] = data
    return pending


def _stored_files(resource: Resource, obj: Any) -> list[tuple[FileField, str]]:
    files = []
    for file_field in resource.files.values():
        public_id = getattr(obj, file_field.public_id_attr, None)
        if public_id:
            files.append((file_field, public_id))
    return files


async def _delete_files(storage: StorageDep, files: list[tuple[FileField, str]]) -> None:
    for file_field, public_id in files:
        try:
            await storage.delete(public_id, resource_type=file_field.resource_type)
        except Exception:
            # Leaving an orphaned file is better than failing the request.
            logger.exception("Could not delete Cloudinary asset %s", public_id)


def _sync_skills(category: SkillCategory, names: list[str]) -> None:
    existing: dict[str, Skill] = {}
    for skill in category.skills:
        existing.setdefault(skill.name, skill)
    kept: list[Skill] = []
    for name in dict.fromkeys(names):  # de-duplicate, keep order
        kept.append(existing.pop(name, None) or Skill(name=name))
    category.skills = kept  # delete-orphan removes the rest


async def _save(
    request: Request,
    db: DbSession,
    storage: StorageDep,
    resource: Resource,
    admin: User,
    *,
    obj: Any | None,
) -> Response:
    form = await request.form()
    raw = _raw_values(resource, form)
    errors: dict[str, str] = {}

    validated = None
    try:
        validated = resource.form.model_validate(raw)
    except ValidationError as exc:
        errors |= _pydantic_errors(exc)

    if validated is not None:
        await _check_business_rules(db, resource, admin, obj, validated, errors)
    pending_uploads = await _read_uploads(resource, form, obj, errors)

    if errors or validated is None:
        raw.pop("password", None)  # never echo a password back into the page
        return await _render_form(
            request,
            db,
            resource,
            admin,
            obj=obj,
            values=raw,
            errors=errors,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    is_new = obj is None
    if is_new:
        obj = resource.model()
        db.add(obj)

    data = validated.model_dump()
    for key, value in data.items():
        if key not in resource.special_fields:
            setattr(obj, key, str(value) if key == "email" else value)

    if resource.model is User and data.get("password"):
        obj.password_hash = await run_in_threadpool(hash_password, data["password"])
    if resource.model is SkillCategory:
        _sync_skills(obj, data["skills"])

    # Upload only after everything validated, so bad forms leave no orphans.
    # Remember the files being replaced; they're deleted once the commit succeeds.
    replaced: list[tuple[FileField, str]] = []
    for name in pending_uploads:
        file_field = resource.files[name]
        old_public_id = getattr(obj, file_field.public_id_attr, None)
        if old_public_id:
            replaced.append((file_field, old_public_id))
    uploaded: list[tuple[FileField, StoredFile]] = []
    try:
        for name, payload in pending_uploads.items():
            file_field = resource.files[name]
            stored = await storage.upload(
                payload,
                folder=file_field.folder,
                resource_type=file_field.resource_type,
                extension=file_field.extension,
            )
            uploaded.append((file_field, stored))
            setattr(obj, file_field.url_attr, stored.url)
            setattr(obj, file_field.public_id_attr, stored.public_id)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        await _delete_files(storage, [(ff, s.public_id) for ff, s in uploaded])
        if not is_new:
            await db.refresh(obj)  # rollback expired it; reload before rendering
        raw.pop("password", None)
        return await _render_form(
            request,
            db,
            resource,
            admin,
            obj=None if is_new else obj,
            values=raw,
            errors={FORM_ERROR: "This conflicts with existing data. Check the values and try again."},
            status_code=status.HTTP_409_CONFLICT,
        )
    except Exception:
        await db.rollback()
        await _delete_files(storage, [(ff, s.public_id) for ff, s in uploaded])
        logger.exception("Saving %s failed", resource.singular)
        raise

    await _delete_files(storage, replaced)

    if resource.model is User and obj.id == admin.id and data.get("password"):
        refresh_fingerprint(request, obj)

    flash(request, f"{resource.singular} “{obj}” was {'created' if is_new else 'saved'}.")
    return _redirect(f"{settings.admin_path}/{resource.slug}/")
