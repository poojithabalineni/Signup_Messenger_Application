"""Add status_updates table for 24-hour WhatsApp-style status updates."""

from alembic import op

revision = "0011_status_updates"
down_revision = "0010_e2ee_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS status_updates (
            id VARCHAR(36) PRIMARY KEY,
            user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            content TEXT NOT NULL,
            bg_color VARCHAR(24) NOT NULL DEFAULT '#005c4b',
            reactions JSON NOT NULL DEFAULT '[]'::json,
            expires_at TIMESTAMPTZ NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_status_updates_user_id ON status_updates (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_status_updates_expires_at ON status_updates (expires_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_status_updates_created_at ON status_updates (created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS status_updates")
