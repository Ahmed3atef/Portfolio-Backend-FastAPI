from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from app.models import Experience, Profile, Project, Skill, SkillCategory, User
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, create_admin, csrf_from, login
from tests.test_security import django_hash

pytestmark = pytest.mark.anyio


def png_bytes(size=(8, 8)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, (0, 255, 136)).save(buf, "PNG")
    return buf.getvalue()


async def form_token(client, url: str) -> str:
    page = await client.get(url)
    assert page.status_code == 200, page.text
    return csrf_from(page.text)


# --- authentication -------------------------------------------------------------


async def test_admin_requires_login(client):
    response = await client.get("/admin/projects/")
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login?next=/admin/projects/"


async def test_login_page_is_hardened(client):
    page = await client.get("/admin/login")
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert "noindex" in page.headers["x-robots-tag"]
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    cookie = page.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=strict" in cookie
    assert "path=/admin" in cookie


async def test_login_success_and_logout(client, db_session):
    await create_admin(db_session)
    response = await login(client)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/"
    dashboard = await client.get("/admin/")
    assert dashboard.status_code == 200
    assert "Welcome back" in dashboard.text

    token = csrf_from(dashboard.text)
    out = await client.post("/admin/logout", data={"csrf_token": token})
    assert out.status_code == 303
    assert (await client.get("/admin/")).status_code == 303


async def test_wrong_password_generic_error(client, db_session):
    await create_admin(db_session)
    response = await login(client, password="wrong-password")
    assert response.status_code == 400
    assert "Invalid email or password." in response.text
    unknown = await login(client, email="nobody@example.com")
    assert unknown.status_code == 400
    assert "Invalid email or password." in unknown.text


async def test_non_admin_or_inactive_cannot_login(client, db_session):
    await create_admin(db_session, email="user@example.com")
    user = (await db_session.scalars(select(User).where(User.email == "user@example.com"))).one()
    user.is_admin = False
    await db_session.commit()
    assert (await login(client, email="user@example.com")).status_code == 400

    user.is_admin, user.is_active = True, False
    await db_session.commit()
    assert (await login(client, email="user@example.com")).status_code == 400


async def test_login_rate_limited(client, db_session):
    await create_admin(db_session)
    for _ in range(5):
        assert (await login(client, password="nope")).status_code == 400
    blocked = await login(client)  # even the right password is blocked now
    assert blocked.status_code == 429
    assert "Too many attempts" in blocked.text


async def test_login_without_csrf_rejected(client, db_session):
    await create_admin(db_session)
    await client.get("/admin/login")
    response = await client.post(
        "/admin/login",
        data={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "csrf_token": "forged"},
    )
    assert response.status_code == 403


async def test_cross_origin_post_rejected(admin_client):
    token = await form_token(admin_client, "/admin/skill-categories/new")
    response = await admin_client.post(
        "/admin/skill-categories/new",
        data={"csrf_token": token, "title": "Evil"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


async def test_open_redirect_blocked(client, db_session):
    await create_admin(db_session)
    page = await client.get("/admin/login")
    response = await client.post(
        "/admin/login",
        data={
            "email": ADMIN_EMAIL,
            "password": ADMIN_PASSWORD,
            "csrf_token": csrf_from(page.text),
            "next": "https://evil.example/admin/",
        },
    )
    assert response.headers["location"] == "/admin/"


async def test_legacy_django_password_login_upgrades_hash(client, db_session):
    db_session.add(
        User(
            email="legacy@example.com",
            password_hash=django_hash("old-django-password"),
            is_admin=True,
            is_active=True,
        ),
    )
    await db_session.commit()
    response = await login(client, email="legacy@example.com", password="old-django-password")
    assert response.status_code == 303
    user = (await db_session.scalars(select(User).where(User.email == "legacy@example.com"))).one()
    await db_session.refresh(user)
    assert user.password_hash.startswith("$argon2id$")
    assert user.last_login is not None


async def test_session_invalidated_when_password_changes(admin_client, db_session):
    user = (await db_session.scalars(select(User).where(User.email == ADMIN_EMAIL))).one()
    user.password_hash = "changed-elsewhere"
    await db_session.commit()
    assert (await admin_client.get("/admin/")).status_code == 303


# --- CRUD -----------------------------------------------------------------------


async def test_every_list_and_new_page_renders(admin_client):
    for slug in ["profiles", "skill-categories", "experiences", "projects", "rewards", "users"]:
        assert (await admin_client.get(f"/admin/{slug}/")).status_code == 200, slug
        assert (await admin_client.get(f"/admin/{slug}/new")).status_code == 200, slug
    assert (await admin_client.get("/admin/nope/")).status_code == 404


async def test_skill_category_crud_with_inline_skills(admin_client, db_session):
    token = await form_token(admin_client, "/admin/skill-categories/new")
    created = await admin_client.post(
        "/admin/skill-categories/new",
        data={"csrf_token": token, "title": "Languages", "skills": "Python\nGo\n\nPython\n"},
    )
    assert created.status_code == 303
    category = (await db_session.scalars(select(SkillCategory))).one()
    api = (await admin_client.get("/api/skills/")).json()
    assert api == [{"title": "Languages", "items": ["Python", "Go"]}]

    python_id = (await db_session.scalars(select(Skill.id).where(Skill.name == "Python"))).one()
    token = await form_token(admin_client, f"/admin/skill-categories/{category.id}/edit")
    await admin_client.post(
        f"/admin/skill-categories/{category.id}/edit",
        data={"csrf_token": token, "title": "Langs", "skills": "Python\nRust"},
    )
    api = (await admin_client.get("/api/skills/")).json()
    assert api == [{"title": "Langs", "items": ["Python", "Rust"]}]
    # Unchanged skills keep their row
    assert (await db_session.scalars(select(Skill.id).where(Skill.name == "Python"))).one() == python_id

    token = await form_token(admin_client, f"/admin/skill-categories/{category.id}/delete")
    deleted = await admin_client.post(
        f"/admin/skill-categories/{category.id}/delete", data={"csrf_token": token}
    )
    assert deleted.status_code == 303
    assert (await admin_client.get("/api/skills/")).json() == []
    assert (await db_session.scalars(select(Skill))).all() == []


async def test_project_create_requires_valid_image(admin_client, storage):
    token = await form_token(admin_client, "/admin/projects/new")
    data = {
        "csrf_token": token,
        "title": "Alpha",
        "description": "desc",
        "source_link": "https://github.com/x/alpha",
        "demo_link": "",
    }
    missing = await admin_client.post("/admin/projects/new", data=data)
    assert missing.status_code == 422
    assert "This file is required." in missing.text

    fake = await admin_client.post(
        "/admin/projects/new",
        data=data,
        files={"image": ("evil.png", b"<?php system($_GET['c']); ?>", "image/png")},
    )
    assert fake.status_code == 422
    assert "valid image" in fake.text
    assert storage.uploaded == []

    ok = await admin_client.post(
        "/admin/projects/new",
        data=data,
        files={"image": ("cover.png", png_bytes(), "image/png")},
    )
    assert ok.status_code == 303
    project = (await admin_client.get("/api/projects/")).json()[0]
    assert project["image_url"].startswith("https://res.cloudinary.com/")
    assert project["demo_url"] is None
    assert project["source_url"] == "https://github.com/x/alpha"


async def test_project_image_replacement_deletes_old_file(admin_client, db_session, storage):
    project = Project(
        title="P", description="d", image_url="https://old", image_public_id="media/project/images/old",
        source_link="https://g.com",
    )  # fmt: skip
    db_session.add(project)
    await db_session.commit()

    token = await form_token(admin_client, f"/admin/projects/{project.id}/edit")
    data = {"csrf_token": token, "title": "P2", "description": "d", "source_link": "https://g.com"}
    # No new file: keeps the current image
    assert (await admin_client.post(f"/admin/projects/{project.id}/edit", data=data)).status_code == 303
    assert storage.deleted == []

    response = await admin_client.post(
        f"/admin/projects/{project.id}/edit",
        data=data,
        files={"image": ("new.png", png_bytes(), "image/png")},
    )
    assert response.status_code == 303
    assert storage.deleted == ["media/project/images/old"]
    await db_session.refresh(project)
    assert project.image_public_id == "media/project/images/fake1"


async def test_validation_errors_are_rendered(admin_client):
    token = await form_token(admin_client, "/admin/experiences/new")
    response = await admin_client.post(
        "/admin/experiences/new",
        data={
            "csrf_token": token,
            "title": "",
            "company": "C",
            "start_date": "2024-05-01",
            "end_date": "2023-01-01",
            "location": "x",
        },
    )
    assert response.status_code == 422
    assert "ValidationError" in response.text


async def test_experience_tasks_one_per_line(admin_client, db_session):
    token = await form_token(admin_client, "/admin/experiences/new")
    response = await admin_client.post(
        "/admin/experiences/new",
        data={
            "csrf_token": token,
            "title": "Eng",
            "company": "C",
            "start_date": "2024-05-01",
            "end_date": "",
            "location": "Remote",
            "tasks": "Built things\n  Shipped things  \n",
        },
    )
    assert response.status_code == 303
    exp = (await db_session.scalars(select(Experience))).one()
    assert exp.tasks == ["Built things", "Shipped things"]
    assert exp.end_date is None


async def test_profile_create_with_cv_validation(admin_client, db_session):
    admin = (await db_session.scalars(select(User))).one()
    token = await form_token(admin_client, "/admin/profiles/new")
    data = {
        "csrf_token": token,
        "user_id": str(admin.id),
        "title": "Backend Dev",
        "phone": "123",
        "location": "Cairo",
        "facebook_url": "https://facebook.com/x",
        "github_url": "https://github.com/x",
        "instagram_url": "https://instagram.com/x",
        "linkedin_url": "https://linkedin.com/in/x",
        "game_url": "https://x.itch.io",
    }
    bad_cv = await admin_client.post(
        "/admin/profiles/new",
        data=data,
        files={
            "image": ("me.png", png_bytes(), "image/png"),
            "cv": ("cv.pdf", b"not a pdf", "application/pdf"),
        },
    )
    assert bad_cv.status_code == 422
    assert "not a valid PDF" in bad_cv.text

    ok = await admin_client.post(
        "/admin/profiles/new",
        data=data,
        files={
            "image": ("me.png", png_bytes(), "image/png"),
            "cv": ("cv.pdf", b"%PDF-1.7\n...", "application/pdf"),
        },
    )
    assert ok.status_code == 303
    profile = (await admin_client.get("/api/profile-data/")).json()
    assert profile["name"] == "Ada Admin"
    assert profile["game_url"] == "https://x.itch.io"  # stored as typed, no trailing slash added
    assert profile["cv_url"].endswith(".pdf")


async def test_invalid_url_rejected(admin_client):
    token = await form_token(admin_client, "/admin/rewards/new")
    response = await admin_client.post(
        "/admin/rewards/new",
        data={"csrf_token": token, "title": "R", "description": "d", "link": "javascript:alert(1)"},
        files={"image": ("r.png", png_bytes(), "image/png")},
    )
    assert response.status_code == 422


async def test_user_management_rules(admin_client, db_session):
    admin = (await db_session.scalars(select(User))).one()

    token = await form_token(admin_client, "/admin/users/new")
    no_pw = await admin_client.post(
        "/admin/users/new",
        data={"csrf_token": token, "email": "new@example.com", "is_active": "on"},
    )
    assert "A password is required" in no_pw.text

    dup = await admin_client.post(
        "/admin/users/new",
        data={"csrf_token": token, "email": ADMIN_EMAIL.upper(), "password": "long-enough-pass"},
    )
    assert "already exists" in dup.text

    ok = await admin_client.post(
        "/admin/users/new",
        data={
            "csrf_token": token,
            "email": "new@example.com",
            "password": "long-enough-pass",
            "is_active": "on",
        },
    )
    assert ok.status_code == 303
    new_user = (await db_session.scalars(select(User).where(User.email == "new@example.com"))).one()
    assert new_user.password_hash.startswith("$argon2id$")
    assert new_user.is_admin is False

    # Can't lock yourself out
    token = await form_token(admin_client, f"/admin/users/{admin.id}/edit")
    demote = await admin_client.post(
        f"/admin/users/{admin.id}/edit",
        data={"csrf_token": token, "email": ADMIN_EMAIL, "is_active": "on"},
    )
    assert demote.status_code == 422
    self_delete = await admin_client.post(f"/admin/users/{admin.id}/delete", data={"csrf_token": token})
    assert self_delete.status_code == 303
    assert (await db_session.get(User, admin.id)) is not None


async def test_changing_own_password_keeps_session(admin_client, db_session):
    admin = (await db_session.scalars(select(User))).one()
    token = await form_token(admin_client, f"/admin/users/{admin.id}/edit")
    response = await admin_client.post(
        f"/admin/users/{admin.id}/edit",
        data={
            "csrf_token": token,
            "email": ADMIN_EMAIL,
            "is_active": "on",
            "is_admin": "on",
            "password": "a-brand-new-password",
        },
    )
    assert response.status_code == 303
    assert (await admin_client.get("/admin/")).status_code == 200


async def test_deleting_user_removes_profile_and_files(admin_client, db_session, storage):
    other = User(email="other@example.com", password_hash="x")
    db_session.add(other)
    await db_session.flush()
    db_session.add(
        Profile(
            user_id=other.id, title="T", image_url="https://i", image_public_id="media/profile/images/p1",
            phone="1", location="x", facebook_url="https://a.b", github_url="https://a.b",
            instagram_url="https://a.b", linkedin_url="https://a.b", cv_url="https://c",
            cv_public_id="media/cv_files/c.pdf", game_url="https://a.b",
        ),
    )  # fmt: skip
    await db_session.commit()

    token = await form_token(admin_client, f"/admin/users/{other.id}/delete")
    response = await admin_client.post(f"/admin/users/{other.id}/delete", data={"csrf_token": token})
    assert response.status_code == 303
    assert sorted(storage.deleted) == ["media/cv_files/c.pdf", "media/profile/images/p1"]
    assert (await admin_client.get("/api/profile-data/")).status_code == 404


async def test_user_supplied_content_is_escaped(admin_client, db_session):
    db_session.add(SkillCategory(title="<img src=x onerror=alert(1)>"))
    await db_session.commit()
    page = await admin_client.get("/admin/skill-categories/")
    assert "<img src=x onerror" not in page.text
    assert "&lt;img src=x onerror=alert(1)&gt;" in page.text


async def test_admin_password_minimum_is_8(admin_client):
    token = await form_token(admin_client, "/admin/users/new")
    base = {"csrf_token": token, "email": "short@example.com", "is_active": "on"}
    too_short = await admin_client.post("/admin/users/new", data=base | {"password": "1234567"})
    assert too_short.status_code == 422
    assert "at least 8 characters" in too_short.text
    ok = await admin_client.post("/admin/users/new", data=base | {"password": "12345678"})
    assert ok.status_code == 303
