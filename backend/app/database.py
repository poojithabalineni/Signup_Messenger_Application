from collections.abc import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


SCHEMA_MIGRATIONS = [
    "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS is_voice_message BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS duration_seconds DOUBLE PRECISION",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS disappearing_duration_seconds INTEGER",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS disappearing_updated_by VARCHAR(36)",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS disappearing_updated_at TIMESTAMPTZ",
    "ALTER TABLE messages ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ",
    "CREATE INDEX IF NOT EXISTS ix_messages_expires_at ON messages (expires_at)",
]


async def connect_db():
    import app.models  # noqa: F401 - register ORM models with Base.metadata
    async with engine.begin() as conn:
        await conn.execute(text("SELECT 1"))
        await conn.run_sync(Base.metadata.create_all)
        if conn.dialect.name == "postgresql":
            for stmt in SCHEMA_MIGRATIONS:
                await conn.execute(text(stmt))


async def close_db():
    await engine.dispose()
