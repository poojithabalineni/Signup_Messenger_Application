"""Add default_message_permissions on conversation_preferences and poll_id on messages.

Revision ID: 0007_permissions_and_polls
Revises: 0006_voice_and_safety
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_permissions_and_polls"
down_revision = "0006_voice_and_safety"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    pref_cols = {c["name"] for c in inspector.get_columns("conversation_preferences")}
    if "default_message_permissions" not in pref_cols:
        op.add_column(
            "conversation_preferences",
            sa.Column("default_message_permissions", sa.JSON(), nullable=True),
        )

    msg_cols = {c["name"] for c in inspector.get_columns("messages")}
    if "poll_id" not in msg_cols:
        op.add_column("messages", sa.Column("poll_id", sa.String(36), nullable=True))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_messages_poll_id ON messages (poll_id)"))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_messages_poll_id"))
    op.drop_column("messages", "poll_id")
    op.drop_column("conversation_preferences", "default_message_permissions")
