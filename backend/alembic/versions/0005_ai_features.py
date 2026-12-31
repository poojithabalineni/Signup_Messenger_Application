"""Add AI-01..06 tables: user_ai_settings, message_embeddings, conversation_summaries, user_tasks.

Revision ID: 0005_ai_features
Revises: 0004_productivity_sync
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_ai_features"
down_revision = "0004_productivity_sync"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("user_ai_settings"):
        op.create_table(
            "user_ai_settings",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("ai_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("smart_replies_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("summaries_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("rewrite_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("assistant_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("preferred_tone", sa.String(30), nullable=False, server_default="neutral"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ix_user_ai_settings_user_id ON user_ai_settings (user_id)"))

    if not inspector.has_table("message_embeddings"):
        op.create_table(
            "message_embeddings",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
            sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("model_version", sa.String(64), nullable=False, server_default="local-bow-v1"),
            sa.Column("embedding_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ix_message_embeddings_message_id ON message_embeddings (message_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_message_embeddings_conversation_id ON message_embeddings (conversation_id)"))

    if not inspector.has_table("conversation_summaries"):
        op.create_table(
            "conversation_summaries",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("start_message_id", sa.String(36), nullable=True),
            sa.Column("end_message_id", sa.String(36), nullable=True),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("model_version", sa.String(64), nullable=False, server_default="local-summary-v1"),
            sa.Column("status", sa.String(20), nullable=False, server_default="completed"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_conversation_summaries_user_id ON conversation_summaries (user_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_conversation_summaries_conversation_id ON conversation_summaries (conversation_id)"))

    if not inspector.has_table("user_tasks"):
        op.create_table(
            "user_tasks",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True),
            sa.Column("source_message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="SET NULL"), nullable=True),
            sa.Column("creator_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("assignee_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("reminder_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("reminder_sent", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("status", sa.String(20), nullable=False, server_default="open"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_user_tasks_creator_id ON user_tasks (creator_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_user_tasks_assignee_id ON user_tasks (assignee_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_user_tasks_status ON user_tasks (status)"))


def downgrade() -> None:
    op.drop_table("user_tasks")
    op.drop_table("conversation_summaries")
    op.drop_table("message_embeddings")
    op.drop_table("user_ai_settings")
