"""Add VOICE-01 and SAFE-01 tables: voice_transcripts, check_ins, check_in_recipients, location_share_grants.

Revision ID: 0006_voice_and_safety
Revises: 0005_ai_features
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_voice_and_safety"
down_revision = "0005_ai_features"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("voice_transcripts"):
        op.create_table(
            "voice_transcripts",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("attachment_id", sa.String(36), sa.ForeignKey("attachments.id", ondelete="CASCADE"), nullable=False),
            sa.Column("transcript_text", sa.Text(), nullable=True),
            sa.Column("language", sa.String(16), nullable=True),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
            sa.Column("model_version", sa.String(64), nullable=False, server_default="none"),
            sa.Column("error_message", sa.String(300), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ix_voice_transcripts_attachment_id ON voice_transcripts (attachment_id)"))

    if not inspector.has_table("check_ins"):
        op.create_table(
            "check_ins",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("creator_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("note", sa.String(500), nullable=True),
            sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("location_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_check_ins_creator_id ON check_ins (creator_id)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_check_ins_deadline_at ON check_ins (deadline_at)"))
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_check_ins_status ON check_ins (status)"))

    if not inspector.has_table("check_in_recipients"):
        op.create_table(
            "check_in_recipients",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("check_in_id", sa.String(36), sa.ForeignKey("check_ins.id", ondelete="CASCADE"), nullable=False),
            sa.Column("recipient_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("check_in_id", "recipient_id", name="uq_checkin_recipient"),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_check_in_recipients_check_in_id ON check_in_recipients (check_in_id)"))

    if not inspector.has_table("location_share_grants"):
        op.create_table(
            "location_share_grants",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("check_in_id", sa.String(36), sa.ForeignKey("check_ins.id", ondelete="CASCADE"), nullable=False),
            sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("recipient_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_location_share_grants_owner_id ON location_share_grants (owner_id)"))


def downgrade() -> None:
    op.drop_table("location_share_grants")
    op.drop_table("check_in_recipients")
    op.drop_table("check_ins")
    op.drop_table("voice_transcripts")
