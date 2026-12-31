"""Add COL-01, COL-02, and COL-03 collaboration tables.

Revision ID: 0003_collaboration
Revises: 0002_security_permissions
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_collaboration"
down_revision = "0002_security_permissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("chat_workspaces"):
        op.create_table(
            "chat_workspaces",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(120), nullable=False),
            sa.Column("description", sa.String(500), nullable=True),
            sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ix_chat_workspaces_conversation_id ON chat_workspaces (conversation_id)"))

    if not inspector.has_table("workspace_items"):
        op.create_table(
            "workspace_items",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), sa.ForeignKey("chat_workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("item_type", sa.String(30), nullable=False),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("content", sa.Text(), nullable=True),
            sa.Column("url", sa.String(1000), nullable=True),
            sa.Column("source_message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="SET NULL"), nullable=True),
            sa.Column("attachment_id", sa.String(36), sa.ForeignKey("attachments.id", ondelete="SET NULL"), nullable=True),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_by", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_workspace_items_workspace_id ON workspace_items (workspace_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_workspace_items_item_type ON workspace_items (item_type)"))

    if not inspector.has_table("workspace_activities"):
        op.create_table(
            "workspace_activities",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), sa.ForeignKey("chat_workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("action", sa.String(64), nullable=False),
            sa.Column("summary", sa.String(300), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_workspace_activities_workspace_id ON workspace_activities (workspace_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_workspace_activities_created_at ON workspace_activities (created_at)"))

    if not inspector.has_table("decision_proposals"):
        op.create_table(
            "decision_proposals",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("voting_mode", sa.String(20), nullable=False, server_default="single"),
            sa.Column("is_anonymous", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("status", sa.String(20), nullable=False, server_default="open"),
            sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_decision_proposals_conversation_id ON decision_proposals (conversation_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_decision_proposals_status ON decision_proposals (status)"))

    if not inspector.has_table("decision_options"):
        op.create_table(
            "decision_options",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("proposal_id", sa.String(36), sa.ForeignKey("decision_proposals.id", ondelete="CASCADE"), nullable=False),
            sa.Column("label", sa.String(200), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_decision_options_proposal_id ON decision_options (proposal_id)"))

    if not inspector.has_table("decision_votes"):
        op.create_table(
            "decision_votes",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("proposal_id", sa.String(36), sa.ForeignKey("decision_proposals.id", ondelete="CASCADE"), nullable=False),
            sa.Column("option_id", sa.String(36), sa.ForeignKey("decision_options.id", ondelete="CASCADE"), nullable=False),
            sa.Column("voter_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("proposal_id", "option_id", "voter_id", name="uq_proposal_option_voter"),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_decision_votes_proposal_id ON decision_votes (proposal_id)"))

    if not inspector.has_table("decision_records"):
        op.create_table(
            "decision_records",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("proposal_id", sa.String(36), sa.ForeignKey("decision_proposals.id", ondelete="CASCADE"), nullable=False),
            sa.Column("winning_option_id", sa.String(36), nullable=True),
            sa.Column("winning_label", sa.String(200), nullable=True),
            sa.Column("total_votes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("summary", sa.String(500), nullable=False),
            sa.Column("closed_by", sa.String(36), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ix_decision_records_proposal_id ON decision_records (proposal_id)"))

    if not inspector.has_table("vault_items"):
        op.create_table(
            "vault_items",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("item_type", sa.String(30), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("content", sa.Text(), nullable=True),
            sa.Column("url", sa.String(1000), nullable=True),
            sa.Column("category", sa.String(60), nullable=False, server_default="general"),
            sa.Column("source_conversation_id", sa.String(36), nullable=True),
            sa.Column("source_message_id", sa.String(36), nullable=True),
            sa.Column("attachment_id", sa.String(36), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_vault_items_user_id ON vault_items (user_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_vault_items_category ON vault_items (category)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_vault_items_created_at ON vault_items (created_at)"))
    op.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_vault_items_fts ON vault_items "
            "USING GIN (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(content, '')))"
        )
    )

    if not inspector.has_table("vault_tags"):
        op.create_table(
            "vault_tags",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(40), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "name", name="uq_user_vault_tag"),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_vault_tags_user_id ON vault_tags (user_id)"))

    if not inspector.has_table("vault_item_tags"):
        op.create_table(
            "vault_item_tags",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("item_id", sa.String(36), sa.ForeignKey("vault_items.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tag_id", sa.String(36), sa.ForeignKey("vault_tags.id", ondelete="CASCADE"), nullable=False),
            sa.UniqueConstraint("item_id", "tag_id", name="uq_vault_item_tag"),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_vault_item_tags_item_id ON vault_item_tags (item_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_vault_item_tags_tag_id ON vault_item_tags (tag_id)"))


def downgrade() -> None:
    op.drop_table("vault_item_tags")
    op.drop_table("vault_tags")
    op.drop_table("vault_items")
    op.drop_table("decision_records")
    op.drop_table("decision_votes")
    op.drop_table("decision_options")
    op.drop_table("decision_proposals")
    op.drop_table("workspace_activities")
    op.drop_table("workspace_items")
    op.drop_table("chat_workspaces")
