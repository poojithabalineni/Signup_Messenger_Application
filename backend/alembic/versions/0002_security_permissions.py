"""Add SEC-01, SEC-02, and SEC-03 tables: message_permissions, attachment_access, security_activities.

Revision ID: 0002_security_permissions
Revises: 0001_initial_schema
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_security_permissions"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("message_permissions"):
        op.create_table(
            "message_permissions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
            sa.Column("policy_json", sa.JSON(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_by", sa.String(36), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ix_message_permissions_message_id ON message_permissions (message_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_message_permissions_expires_at ON message_permissions (expires_at)"))

    if not inspector.has_table("attachment_access"):
        op.create_table(
            "attachment_access",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("attachment_id", sa.String(36), sa.ForeignKey("attachments.id", ondelete="CASCADE"), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_by", sa.String(36), nullable=True),
            sa.Column("policy", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ix_attachment_access_attachment_id ON attachment_access (attachment_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_attachment_access_revoked_at ON attachment_access (revoked_at)"))

    if not inspector.has_table("security_activities"):
        op.create_table(
            "security_activities",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("description", sa.String(300), nullable=False),
            sa.Column("ip_address", sa.String(64), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_security_activities_user_id ON security_activities (user_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_security_activities_event_type ON security_activities (event_type)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_security_activities_created_at ON security_activities (created_at)"))


def downgrade() -> None:
    op.drop_table("security_activities")
    op.drop_table("attachment_access")
    op.drop_table("message_permissions")
