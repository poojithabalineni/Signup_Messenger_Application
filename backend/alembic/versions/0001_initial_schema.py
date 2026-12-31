"""Initial schema baseline and security/performance indexes.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Ensure schema matches current SQLAlchemy models safely without dropping existing data.
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_messages_conv_created ON messages (conversation_id, created_at)"))
    op.execute(
        sa.text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_messages_client_idempotency "
            "ON messages (conversation_id, sender_id, client_message_id) WHERE client_message_id IS NOT NULL"
        )
    )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_refresh_tokens_family_id ON refresh_tokens (family_id)"))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS uq_messages_client_idempotency"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_messages_conv_created"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_refresh_tokens_family_id"))
