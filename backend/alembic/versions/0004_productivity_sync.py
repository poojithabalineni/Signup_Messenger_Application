"""Add COL-04 and COL-06 tables: user_inbox_rules, message_categories, conversation_events.

Revision ID: 0004_productivity_sync
Revises: 0003_collaboration
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "0004_productivity_sync"
down_revision = "0003_collaboration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("user_inbox_rules"):
        op.create_table(
            "user_inbox_rules",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("classification_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("rules_json", sa.JSON(), nullable=False),
            sa.Column("muted_categories", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ix_user_inbox_rules_user_id ON user_inbox_rules (user_id)"))

    if not inspector.has_table("message_categories"):
        op.create_table(
            "message_categories",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
            sa.Column("category", sa.String(30), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("reason", sa.String(200), nullable=True),
            sa.Column("is_user_override", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "message_id", name="uq_user_message_category"),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_message_categories_user_id ON message_categories (user_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_message_categories_message_id ON message_categories (message_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_message_categories_category ON message_categories (category)"))

    if not inspector.has_table("conversation_events"):
        op.create_table(
            "conversation_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_type", sa.String(30), nullable=False),
            sa.Column("source_message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="SET NULL"), nullable=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("origin", sa.String(20), nullable=False, server_default="manual"),
            sa.Column("status", sa.String(20), nullable=False, server_default="confirmed"),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_conversation_events_conversation_id ON conversation_events (conversation_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_conversation_events_event_at ON conversation_events (event_at)"))


def downgrade() -> None:
    op.drop_table("conversation_events")
    op.drop_table("message_categories")
    op.drop_table("user_inbox_rules")
