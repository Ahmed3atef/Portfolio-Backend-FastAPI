# 🎨 Portfolio API (FastAPI)

The backend for a personal portfolio website. It provides a public JSON API for the React frontend, a secure admin panel for managing content, and a landing page.

It replaces the old Django backend (`../Portfolio-Backend`) while keeping **the same endpoints and the same JSON**. The frontend only needs a new base URL.

**Stack:**

| Area | Tools |
| --- | --- |
| Core | Python **3.14**, `fastapi[standard]`, Pydantic v2, pydantic-settings |
| Database | SQLAlchemy 2 (async) with **asyncpg**, **Alembic**, PostgreSQL (Neon) |
| Pages & security | Jinja2, argon2 (pwdlib) |
| External services | aiosmtplib, Cloudinary |
| Tooling | uv, pytest, ruff |

---

## Contents

1. [Quick start (local)](#1-quick-start-local)
2. [Architecture](#2-architecture)
3. [Public API](#3-public-api)
4. [Admin panel](#4-admin-panel)
5. [Security](#5-security)
6. [Data model](#6-data-model)
7. [Configuration](#7-configuration)
8. [Database migrations](#8-database-migrations)
9. [Moving production off Django](#9-moving-production-off-django)
10. [Testing](#10-testing)
11. [Deployment (FastAPI Cloud)](#11-deployment-fastapi-cloud)
12. [Changes compared to the Django backend](#12-changes-compared-to-the-django-backend)

---

## 1. Quick start (local)

Everything here runs against a **local Docker Postgres**. Nothing touches production.

### 1.1 Prerequisites

- [uv](https://docs.astral.sh/uv/). It installs Python 3.14 itself.
- Docker.

### 1.2 Local Postgres

Skip `docker run` if the `postgres-test` container already exists.

```bash
docker run -d --name postgres-test -e POSTGRES_PASSWORD=postgres -p 5432:5432 postgres:latest
docker exec postgres-test psql -U postgres -c "CREATE DATABASE portfolio_dev;"
docker exec postgres-test psql -U postgres -c "CREATE DATABASE portfolio_test;"
docker exec postgres-test psql -U postgres -c "CREATE DATABASE portfolio_migrate_test;"
```

### 1.3 Install

```bash
cd Portfolio-Backend-FastAPI
uv sync
```

### 1.4 Local settings: `.env.local`

Settings load `.env` (production values) and then **`.env.local`, which overrides it**. Both are git-ignored. Create `.env.local`:

```dotenv
DEBUG=True
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/portfolio_dev
SECRET_KEY=local-dev-only-secret-key-change-me-0123456789abcdef
CLOUDINARY_CLOUD_NAME=<your cloud name>   # same as .env, so image URLs resolve
MAIL_HOST=localhost
MAIL_PORT=1025
MAIL_USE_TLS=False
MAIL_HOST_USER=dev@example.com
MAIL_HOST_PASSWORD=
```

Check that you're on the local database:

```bash
uv run python -c "from app.config import settings; print(settings.database.host)"   # → localhost
```

### 1.5 Load data into the local database (pick one)

**A) A local copy of your real data (best preview).**

`pg_dump` only **reads** from production. The restore and the migration then happen locally.

```bash
# Read-only export of production
docker run --rm -v "$PWD":/out postgres:latest \
  pg_dump --no-owner --format=custom --file=/out/prod_snapshot.dump "<your Neon DATABASE_URL>"

# Restore into the LOCAL dev database
docker exec postgres-test psql -U postgres -c "DROP DATABASE IF EXISTS portfolio_dev;" -c "CREATE DATABASE portfolio_dev;"
docker cp prod_snapshot.dump postgres-test:/tmp/prod_snapshot.dump
docker exec postgres-test pg_restore -U postgres --no-owner -d portfolio_dev /tmp/prod_snapshot.dump

# New tables + copy the Django rows into them (local only)
uv run alembic upgrade head
uv run python -m scripts.migrate_from_django --dry-run --show-urls   # report only
uv run python -m scripts.migrate_from_django                         # real copy
```

Delete `prod_snapshot.dump` when you're done. It contains your data and password hashes (`*.dump` is git-ignored).

**B) Sample data only:**

```bash
docker exec postgres-test psql -U postgres -c "DROP DATABASE IF EXISTS portfolio_dev;" -c "CREATE DATABASE portfolio_dev;"
cat tests/fixtures/django_schema.sql tests/fixtures/django_data.sql | docker exec -i postgres-test psql -U postgres -d portfolio_dev
uv run alembic upgrade head
uv run python -m scripts.migrate_from_django
```

### 1.6 Create an admin

```bash
uv run python -m scripts.create_admin --email you@example.com
```

With option A, your existing Django admin password also works. It is upgraded to argon2 on your first login.

### 1.7 Run

```bash
uv run fastapi dev
```

| Open | You should see |
| --- | --- |
| <http://127.0.0.1:8000/> | the CYBERNETIC CORE landing page |
| <http://127.0.0.1:8000/docs> | Swagger with every endpoint |
| <http://127.0.0.1:8000/api/profile-data/> | your profile JSON |
| <http://127.0.0.1:8000/admin/> | login → the IDE-style admin panel |

> If the Cloudinary keys are set, files uploaded in the admin go to **your real Cloudinary account**. Use test images, or delete what you upload.

### 1.8 Optional extras

- **Frontend against the local API:** set `API_BASE_URL = "http://127.0.0.1:8000/api"` in `Portfolio-Frontend/src/services/api.js`, then run `npm run dev`. Ports 5173 and 3000 are already allowed by CORS.
- **See the contact emails:** run `docker run -d --name mailpit -p 1025:1025 -p 8025:8025 axllent/mailpit`, submit the form, then open <http://localhost:8025>.

---

## 2. Architecture

```text
app/
├── main.py           FastAPI app: middleware, routers, static files, error pages, /health
├── config.py         Settings (pydantic-settings), same env names as the Django app
├── db_url.py         Turns a Neon/libpq URL into asyncpg settings (SSL, pooler)
├── database.py       Async engine, session factory, Base with naming conventions
├── dependencies.py   DbSession dependency alias
├── paths.py          Template/static directories
├── templating.py     Jinja2 environment + template helpers
├── models/           SQLAlchemy 2 models (Mapped[] style), one file per table
├── schemas/          Pydantic API schemas, one module per domain
│   ├── base.py       ORMModel, DetailResponse
│   ├── profile.py  skill.py  experience.py  project.py  reward.py  contact.py
├── api/
│   ├── content.py    profile / skills / experience / projects / rewards (GET)
│   └── contact.py    POST /api/contact/
├── admin/
│   ├── router.py     login/logout, dashboard, generic CRUD routes
│   ├── auth.py       session auth, CSRF, flash messages, safe redirects
│   ├── resources.py  declarative spec of every model shown in the admin
│   ├── forms.py      Pydantic models that validate admin forms
│   └── uploads.py    image/PDF upload validation
├── services/
│   ├── storage.py    Cloudinary upload/delete + Django-compatible URL builder
│   ├── mail.py       SMTP mailer + email rendering
│   ├── security.py   argon2 hashing + legacy Django pbkdf2 verification
│   └── rate_limit.py In-memory sliding-window rate limiter
├── templates/        index.html, error.html, admin/*, emails/*
└── static/           core/ (landing page assets), admin/ (admin CSS/JS)
alembic/              Migrations (env.py manages only the app's tables)
scripts/
├── migrate_from_django.py   one-time copy of Django data into the new tables
├── drop_django_tables.py    removes the old Django tables (after the copy)
└── create_admin.py          create/promote an admin user
tests/                pytest suite + SQL fixtures replicating the Django schema
```

**Design choices:**

- **Fully async.** Every database query, the SMTP client, and (through a threadpool) Cloudinary and password hashing run without blocking the event loop.
- **Replaceable services.** `get_db`, `get_storage` and `get_mailer` are FastAPI dependencies, so tests swap in a transactional session, fake storage and an outbox mailer.
- **Shapes live in schemas, display logic in models.** `Profile.name`, `SkillCategory.items` and `Experience.dates` are model properties that the Pydantic schemas read with `from_attributes`.
- **One spec drives the admin.** `admin/resources.py` describes each model's fields, columns and files. A single set of routes and templates renders all of them, so validation and security checks behave the same everywhere.

---

## 3. Public API

These are the same paths and JSON the Django API returned, including field order. All routes use trailing slashes. A `GET` without the slash redirects (307).

| Method | Path | Response |
| --- | --- | --- |
| `GET` | `/api/profile-data/` | The **first** profile, as an object. 404 `{"detail": "No profiles found."}` if there is none |
| `GET` | `/api/skills/` | `[{"title": str, "items": [str]}]` |
| `GET` | `/api/experience/` | `[{"title", "company", "dates", "location", "tasks": [str]}]` |
| `GET` | `/api/projects/` | `[{"title", "description", "image_url", "source_url", "demo_url": str or null}]` |
| `GET` | `/api/rewards/` | `[{"title", "description", "image_url", "credential_url"}]` |
| `POST` | `/api/contact/` | Body `{"name", "email", "message"}` → `{"message": "ok"}` |
| `GET` | `/health` | `{"status": "healthy"}`, or 503 if the database is down |

**Field details:**

- Each list endpoint has a detail route `/{id}/` that returns 404 `{"detail": "... not found."}` for unknown ids.
- Profile `name` is `"first last"` from the linked user, and `email` comes from the user too.
- Experience `dates` is formatted like `"[January 2023] - [Present]"`.

**Ordering:**

- Experience: `start_date` DESC, then `end_date` DESC with NULLs first. Same as Django on Postgres.
- Rewards: `date_earned` DESC with NULLs first.
- Skills and projects: by id, so the order is stable.

**Contact endpoint:**

- Validates `name` (1–255 characters, single line), `email` (valid address) and `message` (1–5000 characters).
- Sends an HTML email plus a plain-text alternative to the site owner, with `Reply-To` set to the visitor.
- **Errors:**
  - Invalid input: `422`.
  - More than 5 messages per 10 minutes per IP: `429` with a `Retry-After` header.
  - SMTP failure: a generic `502`. The real error is only logged, never sent to the client.
- **Honeypot:** the optional `website` field is hidden from people. If a bot fills it in, the endpoint returns `ok` and sends nothing.

**Docs:** `/docs` (Swagger) and `/redoc`. The old `/swagger/` and `/swagger.json` URLs redirect to them.

---

## 4. Admin panel

`/admin/` is a server-rendered admin with a **dark IDE/terminal theme**. It replaces the Django Admin.

- **Layout:**
  - A file-explorer sidebar, editor tabs, and a shell-prompt breadcrumb.
  - A VS Code–style status bar.
  - Forms whose labels look like typed fields (`title: str = # Title`).
  - Dashboard cards with live counts.
- **Sections:** Profiles, Skill categories (skills edited inline, one per line), Experience (tasks one per line), Projects, Rewards, Users.
- **Each section** has a list with a `grep` filter (press `/` to focus it), plus create, edit and delete-with-confirmation pages.
- **Uploads:**
  - Profile image and CV (PDF), project and reward images.
  - Each upload shows a live preview.
  - Uploads go to Cloudinary. A replaced or deleted file is also removed from Cloudinary.
- **No JavaScript required.** Plain HTML forms using POST → redirect → GET. `admin.js` only adds the filter and the upload previews.
- **Admin rules:** you can't delete your own account, remove your own admin rights, or deactivate yourself.
- **Create an admin from the CLI:** `uv run python -m scripts.create_admin --email you@example.com`.

---

## 5. Security

| Area | Measures |
| --- | --- |
| Sessions | Signed cookie (`portfolio_admin`), with `HttpOnly`, `Secure` (prod), `SameSite=Strict` and `Path=/admin`. Idle timeout of 4 h and an absolute limit of 24 h. A fresh session starts at login. Changing a password **invalidates** other sessions (password-hash fingerprint) |
| CSRF | Every POST needs a per-session token (constant-time compare). Cross-origin `Origin` headers are rejected |
| Login | argon2id hashes. A generic "invalid email or password" message. A dummy hash check when the email is unknown, so timing doesn't reveal which emails exist. Rate-limited to 5 failures per 15 min, per IP and per email. Only active admins can log in. Redirects after login are restricted to admin paths (no open redirects) |
| Legacy passwords | Django `pbkdf2_sha256` hashes are verified and **upgraded to argon2** on first login |
| Uploads | Size limits (5 MB images, 10 MB CV). Images are verified by content with Pillow (JPEG/PNG/WEBP/GIF only, decompression-bomb guard). The CV needs a `.pdf` extension **and** a `%PDF-` header. Files get random names, and client filenames are never used |
| XSS / clickjacking | Jinja autoescaping. Strict **CSP** (`script-src 'self'`, no inline scripts or styles) on every HTML page except the docs. `X-Frame-Options: DENY`, `frame-ancestors 'none'` |
| Headers | `nosniff`, `Referrer-Policy`, `Permissions-Policy`, `COOP`, HSTS in production. Admin pages add `Cache-Control: no-store` and `X-Robots-Tag: noindex` |
| API | Typed responses, so nothing extra leaks. CORS is limited to the configured origins with GET/POST only |
| Secrets | `SecretStr` settings and no insecure defaults: `SECRET_KEY` is required with at least 32 characters. Tests never read `.env` |
| Database safety | The scripts refuse any non-local host unless you pass `--confirm-host <host>`. Alembic ignores tables it doesn't own |

---

## 6. Data model

| Table | Columns |
| --- | --- |
| `users` | `id`, `email` (unique), `password_hash`, `first_name`, `last_name`, `is_active`, `is_admin`, `last_login`, `created_at` |
| `profiles` | `id`, `user_id` → users (unique, cascade), `title`, `image_url`, `image_public_id`, `description`, `phone`, `location`, `facebook_url`, `github_url`, `instagram_url`, `linkedin_url`, `cv_url`, `cv_public_id`, `game_url` |
| `skill_categories` | `id`, `title` |
| `skills` | `id`, `category_id` → skill_categories (cascade, indexed), `name` |
| `experiences` | `id`, `title`, `company`, `start_date`, `end_date`, `location`, `tasks` (JSONB) |
| `projects` | `id`, `title`, `description`, `image_url`, `image_public_id`, `source_link`, `demo_link` |
| `rewards` | `id`, `title`, `description`, `image_url`, `image_public_id`, `link`, `date_earned` |

**Notes:**

- Ids are `BIGINT GENERATED BY DEFAULT AS IDENTITY`, so the copied Django ids are kept.
- Files are stored as their **full Cloudinary URL** plus the Cloudinary `public_id`, which is used to delete or replace them.
- Constraint names follow a fixed naming convention, so Alembic diffs stay stable.

---

## 7. Configuration

Settings come from environment variables. Locally they are also read from `.env`, then `.env.local`, which overrides it. The names match the old Django app, so the existing `.env` works unchanged. See `.env.example`.

| Variable | Default | Notes |
| --- | --- | --- |
| `DATABASE_URL` | required | `postgresql://…`. Neon's `sslmode`/`channel_binding` are converted for asyncpg. With a `-pooler` host, asyncpg's statement cache is turned off |
| `SECRET_KEY` | required | At least 32 characters. Signs the session cookie |
| `DEBUG` | `False` | `True` = cookies allowed over plain HTTP, no HSTS |
| `CLOUDINARY_CLOUD_NAME` / `_API_KEY` / `_API_SECRET` | empty | Needed for uploads and for the copy script's URLs |
| `MAIL_HOST` / `MAIL_PORT` | `localhost` / `587` | Port 465 uses implicit TLS, otherwise STARTTLS (see `MAIL_USE_TLS`) |
| `MAIL_HOST_USER` / `MAIL_HOST_PASSWORD` | empty | SMTP login. Also the default sender and contact recipient |
| `MAIL_USE_TLS` | `True` | |
| `MAIL_FROM` / `CONTACT_RECIPIENT` | `MAIL_HOST_USER` | |
| `CORS_ORIGINS` | GitHub Pages + localhost:5173/3000 | Comma-separated or a JSON list |
| `ALLOWED_HOSTS` | `*` | When set, enables `TrustedHostMiddleware` |
| `ADMIN_PATH` | `/admin` | |
| `FRONTEND_URL` | the GitHub Pages site | Linked from the landing page and the admin |
| `MAX_IMAGE_MB` / `MAX_CV_MB` | `5` / `10` | |
| `CONTACT_RATE_LIMIT` / `CONTACT_RATE_WINDOW_SECONDS` | `5` / `600` | |
| `LOGIN_RATE_LIMIT` / `LOGIN_RATE_WINDOW_SECONDS` | `5` / `900` | |
| `SESSION_MAX_AGE_SECONDS` | `14400` | Admin idle timeout |

> The rate limiters keep their counts in memory, per process. That's fine for a single instance. Use Redis if you run several replicas.

---

## 8. Database migrations

```bash
uv run alembic upgrade head                                  # apply migrations
uv run alembic revision --autogenerate -m "add something"   # after changing app/models/
uv run alembic check                                         # do models and DB match?
```

**How Alembic is set up:**

- `alembic/env.py` uses the same URL handling as the app (asyncpg, Neon SSL/pooler).
- It **only manages the app's own tables**. Other tables, such as the old Django ones, are ignored, so autogenerate never proposes dropping them.

---

## 9. Moving production off Django

The Django tables (`core_user`, `home_*`, …) and the new tables live side by side in the same database. The copy never modifies the Django tables.

1. **Safety copy:** create a Neon branch of production.
2. **Rehearse locally first** (see §1.5 A).
3. Create the new tables: `uv run alembic upgrade head`.
4. Copy the data:
   - Run `uv run python -m scripts.migrate_from_django --dry-run` first, then run it again without `--dry-run`.
   - It works in **one transaction**, so any error means nothing is written.
   - It keeps every id, turns the Cloudinary names into the exact URLs Django served (same SDK call, `media/` prefix, `image` vs `raw`), and resets the id sequences.
   - Then it re-reads every row and compares each field with the source.
   - Options: `--replace` (overwrite the new tables), `--check-live <old-api-url>` (compare URLs with the running Django API), `--show-urls`.
   - A non-local database needs `--confirm-host <host>`.
5. Deploy the FastAPI app and switch the frontend's `API_BASE_URL`. Keep Django running for a while as a fallback.
6. **Cleanup:**
   - `uv run python -m scripts.drop_django_tables` lists the tables it would drop.
   - Add `--confirm` to make a `pg_dump` backup and drop them, including the leftover `silk_*` / `explorer_*` tables.
   - It refuses to drop anything if the copy hasn't been done.
   - It drops without `CASCADE`, so anything unexpected that depends on those tables blocks the drop.

---

## 10. Testing

```bash
uv run pytest                                  # 75 tests
uv run ruff check . && uv run ruff format --check .
```

**Test setup:**

- **Databases:** tests use the local databases `portfolio_test` and `portfolio_migrate_test`. You can override them with `TEST_DATABASE_URL` and `TEST_MIGRATE_DATABASE_URL`. They refuse to run against a non-local host and never read `.env`.
- **Isolation:** each API/admin test runs inside a transaction that is rolled back afterwards. Cloudinary and SMTP are replaced by fakes.

**Coverage:**

- **Django ports:** all 9 original Django tests.
- **API:** the exact JSON contract (field names and order), ordering, 404s, CORS and security headers.
- **Contact:** escaping in the email, honeypot, rate limit, header injection, SMTP failure without leaking errors.
- **Admin:** auth, CSRF, `Origin` checks, open redirects, rate limiting, Django-hash upgrade, session invalidation, CRUD, upload validation, file cleanup, XSS escaping.
- **Copy and cleanup scripts:**
  - The copy script runs against a replica of the real Django schema, checking ids, URLs, sequences, dry-run, `--replace` and rollback on failure.
  - The drop script's safety checks are tested too.
  - `alembic check` must stay clean.

---

## 11. Deployment (FastAPI Cloud)

`pyproject.toml` sets the entrypoint: `[tool.fastapi] entrypoint = "app.main:app"`.

```bash
uv run fastapi login
uv run fastapi deploy
```

1. Set the variables from §7 in the FastAPI Cloud dashboard: at least `DATABASE_URL`, `SECRET_KEY`, `DEBUG=False`, the Cloudinary keys and the mail settings. `.env` / `.env.local` are local-only. Check that they are not uploaded with the deploy.
2. Run migrations from your machine against the production `DATABASE_URL` before the first deploy (§9).
3. After deploying, check `/health` and `/api/profile-data/`, then update the frontend's `API_BASE_URL`. If the frontend's origin is not in the defaults, add it to `CORS_ORIGINS`.

A `Dockerfile` (multi-stage, uv, non-root) is included for other hosts.

---

## 12. Changes compared to the Django backend

| | Django | FastAPI |
| --- | --- | --- |
| API paths & JSON | — | identical (plus stable ordering for skills and projects) |
| Contact validation error | 400 | 422 (the frontend treats both the same) |
| Contact SMTP error | 500 with the raw error text | generic 502, error only logged |
| Contact abuse protection | none | rate limit, honeypot, header-injection check |
| Admin | Django Admin | custom Jinja admin (IDE theme) with CSRF, rate limiting, strict CSP |
| Passwords | pbkdf2 | argon2id (old hashes upgraded on login) |
| Files in DB | Cloudinary name | full URL + `public_id` |
| Docs | `/swagger/`, `/redoc/` | `/docs`, `/redoc` (old URLs redirect) |
| Python | 3.12 | 3.14 |
