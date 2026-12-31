"""Add per-user chat lock fields (is_locked, bcrypt lock_pin_hash) to conversation_preferences."""

from alembic import op

revision = "0009_chat_lock"
down_revision = "0008_enhancements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE conversation_preferences ADD COLUMN IF NOT EXISTS is_locked BOOLEAN NOT NULL DEFAULT FALSE")
    op.execute("ALTER TABLE conversation_preferences ADD COLUMN IF NOT EXISTS lock_pin_hash VARCHAR(255)")


def downgrade() -> None:
    op.execute("ALTER TABLE conversation_preferences DROP COLUMN IF EXISTS lock_pin_hash")
    op.execute("ALTER TABLE conversation_preferences DROP COLUMN IF EXISTS is_locked")
