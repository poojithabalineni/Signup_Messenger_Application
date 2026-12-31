"""Shared Pytest fixtures for LAN Messenger backend tests.

IMPORTANT:
- Uses an isolated PostgreSQL database (`lan_messenger_test`) derived from DATABASE_URL
  so tests NEVER touch or pollute the production `lan_messenger` database.
- Overrides FastAPI's `get_db` dependency to bind every HTTP request to the test database.
- Mocks outbound SMTP email calls so tests never send real emails.
"""

import os
import uuid
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.pool import NullPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Derive isolated test database URL BEFORE importing app modules
_BASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://postgres:postgres@postgres:5432/lan_messenger")
if "lan_messenger_test" not in _BASE_URL:
    _prefix, _sep, _dbname = _BASE_URL.rpartition("/")
    TEST_DATABASE_URL = f"{_prefix}/lan_messenger_test"
    ADMIN_DATABASE_URL = f"{_prefix}/postgres"
else:
    TEST_DATABASE_URL = _BASE_URL
    ADMIN_DATABASE_URL = _BASE_URL.rpartition("/")[0] + "/postgres"

os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from app import database as app_db  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
import app.models  # noqa: F401, E402
from app.models import User  # noqa: E402
from app.security import create_access_token, hash_password  # noqa: E402


async def _ensure_test_database() -> None:
    """Create the isolated `lan_messenger_test` database if it does not already exist."""
    admin_engine = create_async_engine(ADMIN_DATABASE_URL, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
    async with admin_engine.connect() as conn:
        exists = (
            await conn.execute(text("SELECT 1 FROM pg_database WHERE datname = 'lan_messenger_test'"))
        ).scalar()
        if not exists:
            await conn.execute(text("CREATE DATABASE lan_messenger_test"))
    await admin_engine.dispose()


@pytest.fixture(scope="session")
async def test_engine():
    """Session-scoped async SQLAlchemy engine pointing strictly at `lan_messenger_test`."""
    await _ensure_test_database()
    engine = create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    # Point module-level engine/sessionmaker at the isolated test DB as well
    app_db.engine = engine
    app_db.AsyncSessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def db_session(test_engine):
    """Provides a clean AsyncSession against the isolated test database."""
    session_factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session
        await session.rollback()


@pytest.fixture
def mock_smtp(mocker):
    """Mocks all outbound SMTP email delivery helpers."""
    return {
        "otp": mocker.patch("app.routers.auth.send_otp_email", new=AsyncMock(return_value=None)),
        "reset": mocker.patch("app.routers.auth.send_password_reset_email", new=AsyncMock(return_value=None)),
        "recovery": mocker.patch("app.routers.auth.send_account_recovery_email", new=AsyncMock(return_value=None)),
        "invite": mocker.patch("app.routers.invites.send_invite_email", new=AsyncMock(return_value=None)),
    }


@pytest.fixture
def client(test_engine, mock_smtp):
    """FastAPI TestClient wired to the isolated test database."""
    session_factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    async def _override_get_db():
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    fastapi_app.dependency_overrides[get_db] = _override_get_db
    with TestClient(fastapi_app, raise_server_exceptions=False) as tc:
        yield tc
    fastapi_app.dependency_overrides.clear()


@pytest.fixture
async def make_user(db_session):
    """Factory fixture creating unique persisted users in the isolated test DB."""

    async def _create(
        label: str = "User",
        email_verified: bool = True,
        password: str = "StrongPass1!",
        auth_provider: str = "local",
    ) -> User:
        suffix = uuid.uuid4().hex[:8]
        user = User(
            first_name=label,
            last_name="Tester",
            full_name=f"{label} Tester",
            username=f"{label.lower()}_{suffix}"[:28],
            email=f"{label.lower()}_{suffix}@example.com",
            email_verified=email_verified,
            auth_provider=auth_provider,
            password_hash=hash_password(password),
        )
        db_session.add(user)
        await db_session.commit()
        await db_session.refresh(user)
        return user

    return _create


@pytest.fixture
def auth_headers():
    """Returns Authorization Bearer headers for a given User."""

    def _headers(user: User) -> dict[str, str]:
        token = create_access_token(str(user.id))
        return {"Authorization": f"Bearer {token}"}

    return _headers
