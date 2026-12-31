"""Add user_invites table and status_updates media/privacy columns."""

from alembic import op

revision = "0012_invites_and_status_media"
down_revision = "0011_status_updates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE status_updates ADD COLUMN IF NOT EXISTS media_filename VARCHAR(255)")
    op.execute("ALTER TABLE status_updates ADD COLUMN IF NOT EXISTS media_mime_type VARCHAR(120)")
    op.execute("ALTER TABLE status_updates ADD COLUMN IF NOT EXISTS privacy VARCHAR(20) NOT NULL DEFAULT 'everyone'")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_invites (
            id VARCHAR(36) PRIMARY KEY,
            inviter_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            code VARCHAR(32) NOT NULL UNIQUE,
            email VARCHAR(255),
            note VARCHAR(200),
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            accepted_by VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
            expires_at TIMESTAMPTZ NOT NULL,
            accepted_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_invites_inviter_id ON user_invites (inviter_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_invites_code ON user_invites (code)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_invites_status ON user_invites (status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS user_invites")
    op.execute("ALTER TABLE status_updates DROP COLUMN IF EXISTS privacy")
    op.execute("ALTER TABLE status_updates DROP COLUMN IF EXISTS media_mime_type")
    op.execute("ALTER TABLE status_updates DROP COLUMN IF EXISTS media_filename")
