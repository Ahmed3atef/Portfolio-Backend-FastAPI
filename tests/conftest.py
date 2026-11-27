import os
import re
from collections.abc import AsyncGenerator
from email.message import EmailMessage

# Must run before anything imports app.config. Tests never read .env / .env.local
# (they hold production / dev settings) and only ever use a local database.
os.environ["APP_TESTING"] = "1"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/portfolio_test",
)
os.environ["SECRET_KEY"] = "test-secret-key-for-testing-only-0123456789"
os.environ["CLOUDINARY_CLOUD_NAME"] = "demo-cloud"
os.environ["CLOUDINARY_API_KEY"] = "test"
os.environ["CLOUDINARY_API_SECRET"] = "test"
os.environ["MAIL_HOST_USER"] = "owner@example.com"
os.environ["DEBUG"] = "False"

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.admin.router import login_limiter
from app.api.contact import contact_limiter
from app.config import settings
from app.database import Base, get_db
from app.db_url import is_production_host
from app.main import app
from app.models import User
from app.services.mail import get_mailer
from app.services.security import hash_password
from app.services.storage import Folder, ResourceType, StoredFile, configure_cloudinary, get_storage

assert not is_production_host(settings.database.host), "Tests must use a local database"

pytest_plugins = ["anyio"]

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="session", autouse=True)
def _cloudinary():
    configure_cloudinary()


@pytest.fixture(scope="session")
def test_engine():
    return create_async_engine(
        settings.database.sqlalchemy_url,
        connect_args=settings.database.connect_args,
        poolclass=NullPool,
    )


@pytest.fixture(scope="session")
async def setup_database(test_engine):
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


@pytest.fixture
async def db_session(test_engine, setup_database) -> AsyncGenerator[AsyncSession]:
    """Each test runs inside a transaction that is rolled back afterwards."""
    conn = await test_engine.connect()
    trans = await conn.begin()
    session_factory = async_sessionmaker(
        bind=conn,
        class_=AsyncSession,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    async with session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()
            await conn.close()


class FakeStorage:
    def __init__(self) -> None:
        self.uploaded: list[tuple[Folder, ResourceType, bytes]] = []
        self.deleted: list[str] = []
        self.fail_uploads = False
        self._n = 0

    async def upload(self, data, *, folder, resource_type, extension=""):
        if self.fail_uploads:
            raise RuntimeError("cloudinary down")
        self._n += 1
        public_id = f"{folder.value}/fake{self._n}{extension}"
        self.uploaded.append((folder, resource_type, data))
        return StoredFile(
            url=f"https://res.cloudinary.com/demo-cloud/{resource_type.value}/upload/v1/{public_id}",
            public_id=public_id,
        )

    async def delete(self, public_id, *, resource_type):
        self.deleted.append(public_id)


class OutboxMailer:
    """Like Django's mail.outbox."""

    def __init__(self) -> None:
        self.outbox: list[EmailMessage] = []
        self.fail = False

    async def send(self, message: EmailMessage) -> None:
        if self.fail:
            raise ConnectionError("SMTP password=hunter2 rejected")
        self.outbox.append(message)


@pytest.fixture
def storage() -> FakeStorage:
    return FakeStorage()


@pytest.fixture
def mailer() -> OutboxMailer:
    return OutboxMailer()


@pytest.fixture
async def client(db_session, storage, mailer) -> AsyncGenerator[AsyncClient]:
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_mailer] = lambda: mailer
    contact_limiter.reset()
    login_limiter.reset()

    # https so the Secure session cookie is sent back, like in production.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as ac:
        yield ac

    app.dependency_overrides.clear()


# --- admin helpers ---------------------------------------------------------------

CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


def csrf_from(html: str) -> str:
    match = CSRF_RE.search(html)
    assert match, "no CSRF token in page"
    return match.group(1)


async def create_admin(db: AsyncSession, email: str = ADMIN_EMAIL, password: str = ADMIN_PASSWORD) -> User:
    user = User(
        email=email,
        password_hash=hash_password(password),
        first_name="Ada",
        last_name="Admin",
        is_active=True,
        is_admin=True,
    )
    db.add(user)
    await db.commit()
    return user


async def login(client: AsyncClient, email: str = ADMIN_EMAIL, password: str = ADMIN_PASSWORD):
    page = await client.get("/admin/login")
    return await client.post(
        "/admin/login",
        data={"email": email, "password": password, "csrf_token": csrf_from(page.text), "next": "/admin/"},
    )


@pytest.fixture
async def admin_client(client, db_session) -> AsyncClient:
    await create_admin(db_session)
    response = await login(client)
    assert response.status_code == 303, response.text
    return client
