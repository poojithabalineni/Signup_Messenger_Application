from collections.abc import AsyncGenerator
import logging
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

logger = logging.getLogger(__name__)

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
        try:
            yield session
        except SQLAlchemyError:
            await session.rollback()
            raise


SCHEMA_MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_number VARCHAR(32)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_phone_number ON users (phone_number)",
    "ALTER TABLE email_otps ADD COLUMN IF NOT EXISTS purpose VARCHAR(32) NOT NULL DEFAULT 'signup'",
    "ALTER TABLE oauth_states ADD COLUMN IF NOT EXISTS provider VARCHAR(32) NOT NULL DEFAULT 'google'",
    "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS is_voice_message BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE attachments ADD COLUMN IF NOT EXISTS duration_seconds DOUBLE PRECISION",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS disappearing_duration_seconds INTEGER",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS disappearing_updated_by VARCHAR(36)",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS disappearing_updated_at TIMESTAMPTZ",
    "ALTER TABLE messages ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ",
    "CREATE INDEX IF NOT EXISTS ix_messages_expires_at ON messages (expires_at)",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS about VARCHAR(300)",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen_visibility VARCHAR(20) NOT NULL DEFAULT 'everyone'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS online_status_visibility VARCHAR(20) NOT NULL DEFAULT 'everyone'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_picture_visibility VARCHAR(20) NOT NULL DEFAULT 'everyone'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS read_receipts_enabled BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE messages ADD COLUMN IF NOT EXISTS is_pinned BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE messages ADD COLUMN IF NOT EXISTS pinned_at TIMESTAMPTZ",
    "ALTER TABLE messages ADD COLUMN IF NOT EXISTS pinned_by VARCHAR(36)",
    "ALTER TABLE refresh_tokens ADD COLUMN IF NOT EXISTS family_id VARCHAR(36) NOT NULL DEFAULT ''",
    "UPDATE refresh_tokens SET family_id = id WHERE family_id = ''",
    "CREATE INDEX IF NOT EXISTS ix_refresh_tokens_family_id ON refresh_tokens (family_id)",
    "ALTER TABLE refresh_tokens ADD COLUMN IF NOT EXISTS replaced_by_id VARCHAR(36)",
    "ALTER TABLE refresh_tokens ADD COLUMN IF NOT EXISTS user_agent VARCHAR(255)",
    "ALTER TABLE refresh_tokens ADD COLUMN IF NOT EXISTS ip_address VARCHAR(64)",
    "ALTER TABLE refresh_tokens ADD COLUMN IF NOT EXISTS last_used_at TIMESTAMPTZ",
    "CREATE INDEX IF NOT EXISTS ix_messages_conv_created ON messages (conversation_id, created_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_messages_client_idempotency ON messages (conversation_id, sender_id, client_message_id) WHERE client_message_id IS NOT NULL",
    "ALTER TABLE conversation_preferences ADD COLUMN IF NOT EXISTS default_message_permissions JSON",
    "ALTER TABLE messages ADD COLUMN IF NOT EXISTS poll_id VARCHAR(36)",
    "CREATE INDEX IF NOT EXISTS ix_messages_poll_id ON messages (poll_id)",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS shared_theme JSON",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS shared_theme_updated_by VARCHAR(36)",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS shared_theme_updated_at TIMESTAMPTZ",
    "ALTER TABLE conversation_events ADD COLUMN IF NOT EXISTS reminder_minutes_before INTEGER",
    "ALTER TABLE conversation_events ADD COLUMN IF NOT EXISTS reminded_at TIMESTAMPTZ",
    "ALTER TABLE conversation_events ADD COLUMN IF NOT EXISTS triggered_at TIMESTAMPTZ",
    "ALTER TABLE conversation_events ADD COLUMN IF NOT EXISTS linked_message_id VARCHAR(36)",
    "CREATE INDEX IF NOT EXISTS ix_conversation_events_triggered_at ON conversation_events (triggered_at)",
    "ALTER TABLE conversation_preferences ADD COLUMN IF NOT EXISTS is_locked BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE conversation_preferences ADD COLUMN IF NOT EXISTS lock_pin_hash VARCHAR(255)",
]


async def connect_db():
    import app.models  # noqa: F401 - register ORM models with Base.metadata
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
            await conn.run_sync(Base.metadata.create_all)
            if conn.dialect.name == "postgresql":
                for stmt in SCHEMA_MIGRATIONS:
                    await conn.execute(text(stmt))
    except SQLAlchemyError:
        logger.exception("Database initialization failed during startup")
        raise


async def close_db():
    await engine.dispose()
