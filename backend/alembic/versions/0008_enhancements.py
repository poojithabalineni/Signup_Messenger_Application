"""Add shared themes, timeline event scheduling fields, location sharing, and call records."""

from alembic import op
import sqlalchemy as sa

revision = "0008_enhancements"
down_revision = "0007_permissions_and_polls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS shared_theme JSON")
    op.execute("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS shared_theme_updated_by VARCHAR(36)")
    op.execute("ALTER TABLE conversations ADD COLUMN IF NOT EXISTS shared_theme_updated_at TIMESTAMPTZ")

    op.execute("ALTER TABLE conversation_events ADD COLUMN IF NOT EXISTS reminder_minutes_before INTEGER")
    op.execute("ALTER TABLE conversation_events ADD COLUMN IF NOT EXISTS reminded_at TIMESTAMPTZ")
    op.execute("ALTER TABLE conversation_events ADD COLUMN IF NOT EXISTS triggered_at TIMESTAMPTZ")
    op.execute("ALTER TABLE conversation_events ADD COLUMN IF NOT EXISTS linked_message_id VARCHAR(36)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_conversation_events_triggered_at ON conversation_events (triggered_at)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS location_messages (
            id VARCHAR(36) PRIMARY KEY,
            conversation_id VARCHAR(36) NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            message_id VARCHAR(36) NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            sender_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            is_live BOOLEAN NOT NULL DEFAULT FALSE,
            latitude DOUBLE PRECISION NOT NULL,
            longitude DOUBLE PRECISION NOT NULL,
            accuracy DOUBLE PRECISION,
            label VARCHAR(200),
            expires_at TIMESTAMPTZ,
            stopped_at TIMESTAMPTZ,
            last_updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_location_messages_conversation_id ON location_messages (conversation_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_location_messages_message_id ON location_messages (message_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_location_messages_sender_id ON location_messages (sender_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_location_messages_expires_at ON location_messages (expires_at)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS call_records (
            id VARCHAR(36) PRIMARY KEY,
            conversation_id VARCHAR(36) NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            caller_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            callee_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            call_type VARCHAR(16) NOT NULL DEFAULT 'voice',
            status VARCHAR(20) NOT NULL DEFAULT 'ringing',
            started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            answered_at TIMESTAMPTZ,
            ended_at TIMESTAMPTZ,
            duration_seconds INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_call_records_conversation_id ON call_records (conversation_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_call_records_caller_id ON call_records (caller_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_call_records_callee_id ON call_records (callee_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_call_records_status ON call_records (status)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_call_records_created_at ON call_records (created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS call_records")
    op.execute("DROP TABLE IF EXISTS location_messages")
    op.execute("DROP INDEX IF EXISTS ix_conversation_events_triggered_at")
    op.execute("ALTER TABLE conversation_events DROP COLUMN IF EXISTS linked_message_id")
    op.execute("ALTER TABLE conversation_events DROP COLUMN IF EXISTS triggered_at")
    op.execute("ALTER TABLE conversation_events DROP COLUMN IF EXISTS reminded_at")
    op.execute("ALTER TABLE conversation_events DROP COLUMN IF EXISTS reminder_minutes_before")
    op.execute("ALTER TABLE conversations DROP COLUMN IF EXISTS shared_theme_updated_at")
    op.execute("ALTER TABLE conversations DROP COLUMN IF EXISTS shared_theme_updated_by")
    op.execute("ALTER TABLE conversations DROP COLUMN IF EXISTS shared_theme")
