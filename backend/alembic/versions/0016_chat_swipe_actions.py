"""Add swipe-action preference columns (is_favourite, muted_until, cleared_at) and user_reports table."""

from alembic import op
import sqlalchemy as sa

revision = "0016_chat_swipe_actions"
down_revision = "0015_status_viewers_invites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    pref_cols = {c["name"] for c in inspector.get_columns("conversation_preferences")}
    if "is_favourite" not in pref_cols:
        op.add_column("conversation_preferences", sa.Column("is_favourite", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    if "muted_until" not in pref_cols:
        op.add_column("conversation_preferences", sa.Column("muted_until", sa.DateTime(timezone=True), nullable=True))
    if "cleared_at" not in pref_cols:
        op.add_column("conversation_preferences", sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True))

    if "user_reports" not in inspector.get_table_names():
        op.create_table(
            "user_reports",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("reporter_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("reported_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("reason", sa.String(length=60), nullable=False),
            sa.Column("details", sa.String(length=500), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_user_reports_reporter_id", "user_reports", ["reporter_id"])
        op.create_index("ix_user_reports_conversation_id", "user_reports", ["conversation_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "user_reports" in inspector.get_table_names():
        op.drop_table("user_reports")
    pref_cols = {c["name"] for c in inspector.get_columns("conversation_preferences")}
    for col in ("cleared_at", "muted_until", "is_favourite"):
        if col in pref_cols:
            op.drop_column("conversation_preferences", col)
