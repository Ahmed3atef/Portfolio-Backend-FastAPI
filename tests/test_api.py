"""Public API tests. The first section ports the Django test-suite 1:1."""

from datetime import date

import pytest

from app.models import Experience, Profile, Project, Reward, Skill, SkillCategory, User

pytestmark = pytest.mark.anyio

IMG = "https://res.cloudinary.com/demo-cloud/image/upload/v1/media/project/images/project_abc"


async def make_profile(db) -> Profile:
    user = User(email="test@example.com", password_hash="x", first_name="John", last_name="Doe")
    profile = Profile(
        user=user,
        title="Software Engineer",
        image_url="https://res.cloudinary.com/demo-cloud/image/upload/v1/media/profile/images/p",
        description="A passionate developer.",
        phone="(555) 123-4567",
        location="San Francisco, CA",
        facebook_url="https://facebook.com/johndoe",
        github_url="https://github.com/johndoe",
        instagram_url="https://instagram.com/johndoe",
        linkedin_url="https://linkedin.com/in/johndoe",
        cv_url="https://res.cloudinary.com/demo-cloud/raw/upload/v1/media/cv_files/cv.pdf",
        game_url="https://johndoe.itch.io/",
    )
    db.add(profile)
    await db.commit()
    return profile


# --- Ported from Django: home/tests/test_endpoints.py -----------------------------


async def test_get_profile_no_data_returns_404(client):
    response = await client.get("/api/profile-data/")
    assert response.status_code == 404
    assert response.json()["detail"] == "No profiles found."


async def test_get_profile_data_returns_200_and_correct_data(client, db_session):
    await make_profile(db_session)
    response = await client.get("/api/profile-data/")
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Software Engineer"
    assert data["name"] == "John Doe"


async def test_get_skills_returns_nested_structure(client, db_session):
    lang = SkillCategory(title="Languages", skills=[Skill(name="Python"), Skill(name="Go")])
    frame = SkillCategory(title="Frameworks", skills=[Skill(name="Django")])
    db_session.add_all([lang, frame])
    await db_session.commit()

    response = await client.get("/api/skills/")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) == 2
    lang_data = next(i for i in data if i["title"] == "Languages")
    assert lang_data["items"] == ["Python", "Go"]  # strings, not objects
    frame_data = next(i for i in data if i["title"] == "Frameworks")
    assert "Django" in frame_data["items"]


async def test_get_experience_returns_list_of_tasks(client, db_session):
    db_session.add(
        Experience(
            title="Senior Backend Engineer",
            company="Tech Corp",
            start_date=date(2023, 1, 1),
            end_date=None,
            location="New York, NY",
            tasks=["Designed microservice architecture.", "Improved API latency."],
        ),
    )
    await db_session.commit()
    response = await client.get("/api/experience/")
    assert response.status_code == 200
    item = response.json()[0]
    assert item["title"] == "Senior Backend Engineer"
    assert item["company"] == "Tech Corp"
    assert item["tasks"] == ["Designed microservice architecture.", "Improved API latency."]


async def test_get_projects_returns_correct_fields_and_image_url(client, db_session):
    db_session.add(
        Project(
            title="Project Alpha",
            description="A microservice e-commerce backend.",
            image_url=IMG,
            image_public_id="media/project/images/project_abc",
            source_link="https://github.com/user/alpha",
            demo_link="https://alpha-demo.com",
        ),
    )
    await db_session.commit()
    response = await client.get("/api/projects/")
    assert response.status_code == 200
    item = response.json()[0]
    assert item["title"] == "Project Alpha"
    assert item["source_url"] == "https://github.com/user/alpha"
    assert item["demo_url"] == "https://alpha-demo.com"
    assert item["image_url"].startswith("http")
    assert "project_abc" in item["image_url"]


async def test_get_rewards_returns_correct_json_keys(client, db_session):
    db_session.add(
        Reward(
            title="AWS Certified Developer",
            description="Expertise in cloud.",
            image_url=IMG,
            link="https://aws.amazon.com/verify/123",
        ),
    )
    await db_session.commit()
    response = await client.get("/api/rewards/")
    assert response.status_code == 200
    item = response.json()[0]
    assert item["title"] == "AWS Certified Developer"
    assert item["credential_url"] == "https://aws.amazon.com/verify/123"
    assert item["image_url"].startswith("http")


# --- Exact contract (field names AND order, as the DRF serializers produced) ------


async def test_profile_contract(client, db_session):
    await make_profile(db_session)
    data = (await client.get("/api/profile-data/")).json()
    assert list(data) == [
        "name", "title", "image_url", "description", "phone", "email", "location",
        "facebook_url", "github_url", "instagram_url", "linkedin_url", "cv_url", "game_url",
    ]  # fmt: skip
    assert data["email"] == "test@example.com"
    assert data["cv_url"].endswith("/raw/upload/v1/media/cv_files/cv.pdf")


async def test_profile_returns_first_profile_and_detail_route(client, db_session):
    first = await make_profile(db_session)
    other = User(email="b@example.com", password_hash="x", first_name="Jane", last_name="Roe")
    db_session.add(
        Profile(
            user=other, title="Second", image_url=IMG, phone="1", location="x",
            facebook_url="https://a.b", github_url="https://a.b", instagram_url="https://a.b",
            linkedin_url="https://a.b", cv_url=IMG, game_url="https://a.b",
        ),
    )  # fmt: skip
    await db_session.commit()
    assert (await client.get("/api/profile-data/")).json()["name"] == "John Doe"
    detail = await client.get(f"/api/profile-data/{first.id}/")
    assert detail.status_code == 200
    assert (await client.get("/api/profile-data/999999/")).status_code == 404


async def test_experience_contract_dates_and_ordering(client, db_session):
    db_session.add_all(
        [
            Experience(
                title="Old",
                company="A",
                start_date=date(2020, 3, 1),
                end_date=date(2021, 7, 31),
                location="x",
                tasks=[],
            ),
            Experience(title="Current", company="B", start_date=date(2023, 1, 15), location="y", tasks=["t"]),
            Experience(
                title="Mid",
                company="C",
                start_date=date(2021, 9, 1),
                end_date=date(2022, 12, 1),
                location="z",
            ),
        ],
    )
    await db_session.commit()
    data = (await client.get("/api/experience/")).json()
    assert [e["title"] for e in data] == ["Current", "Mid", "Old"]
    assert list(data[0]) == ["title", "company", "dates", "location", "tasks"]
    assert data[0]["dates"] == "[January 2023] - [Present]"
    assert data[2]["dates"] == "[March 2020] - [July 2021]"
    assert data[1]["tasks"] == []


async def test_projects_contract_with_null_demo(client, db_session):
    db_session.add(Project(title="P", description="d", image_url=IMG, source_link="https://g.com/p"))
    await db_session.commit()
    data = (await client.get("/api/projects/")).json()
    assert list(data[0]) == ["title", "description", "image_url", "source_url", "demo_url"]
    assert data[0]["demo_url"] is None


async def test_rewards_contract_and_ordering(client, db_session):
    db_session.add_all(
        [
            Reward(
                title="Older",
                description="d",
                image_url=IMG,
                link="https://a.b",
                date_earned=date(2024, 1, 1),
            ),
            Reward(title="Undated", description="d", image_url=IMG, link="https://a.b"),
            Reward(
                title="Newer",
                description="d",
                image_url=IMG,
                link="https://a.b",
                date_earned=date(2025, 6, 1),
            ),
        ],
    )
    await db_session.commit()
    data = (await client.get("/api/rewards/")).json()
    # Same as Django's ordering=['-date_earned'] on Postgres (NULLs first for DESC).
    assert [r["title"] for r in data] == ["Undated", "Newer", "Older"]
    assert list(data[0]) == ["title", "description", "image_url", "credential_url"]


@pytest.mark.parametrize("path", ["skills", "experience", "projects", "rewards", "profile-data"])
async def test_detail_routes_404(client, path):
    response = await client.get(f"/api/{path}/424242/")
    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


async def test_list_without_trailing_slash_redirects(client):
    response = await client.get("/api/skills")
    assert response.status_code == 307
    assert response.headers["location"].endswith("/api/skills/")


async def test_cors_allows_frontend_origin(client):
    response = await client.get("/api/skills/", headers={"Origin": "https://ahmed3atef.github.io"})
    assert response.headers["access-control-allow-origin"] == "https://ahmed3atef.github.io"
    other = await client.get("/api/skills/", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers


async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


async def test_landing_page_and_legacy_docs_redirect(client):
    page = await client.get("/")
    assert page.status_code == 200
    assert "CYBERNETIC CORE" in page.text
    assert "[ OK ]</span> database" in page.text  # live DB status line
    assert "cdnjs" not in page.text  # no third-party assets
    assert "style-src 'self';" in page.headers["Content-Security-Policy"]
    assert (await client.get("/swagger/")).headers["location"] == "/docs"
    assert (await client.get("/docs")).status_code == 200


async def test_security_headers_on_api(client):
    response = await client.get("/api/skills/")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "strict-transport-security" not in response.headers  # host "test" counts as local


async def test_unknown_api_route_is_json_404(client):
    response = await client.get("/api/nope/")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


async def test_unknown_page_is_html_404(client):
    response = await client.get("/nope")
    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]


async def test_landing_page_reports_database_failure(client):
    from app.database import get_db
    from app.main import app

    class BrokenSession:
        async def execute(self, *_args, **_kwargs):
            raise ConnectionError("db down")

    async def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    page = await client.get("/")
    assert page.status_code == 200
    assert "[FAIL]" in page.text
    assert "unreachable" in page.text


async def test_error_page_uses_terminal_theme(client):
    page = await client.get("/does-not-exist")
    assert page.status_code == 404
    assert "HTTP 404" in page.text
    assert "admin/admin.css" in page.text
