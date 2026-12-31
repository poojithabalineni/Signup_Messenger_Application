"""Add viewers JSON column on status_updates and email delivery tracking on user_invites."""

from alembic import op
import sqlalchemy as sa

revision = "0015_status_viewers_invites"
down_revision = "0014_oauth_states"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    status_cols = {c["name"] for c in inspector.get_columns("status_updates")}
    if "viewers" not in status_cols:
        op.add_column(
            "status_updates",
            sa.Column("viewers", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        )

    invite_cols = {c["name"] for c in inspector.get_columns("user_invites")}
    if "email_sent_at" not in invite_cols:
        op.add_column("user_invites", sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True))
    if "email_error" not in invite_cols:
        op.add_column("user_invites", sa.Column("email_error", sa.String(length=300), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    status_cols = {c["name"] for c in inspector.get_columns("status_updates")}
    if "viewers" in status_cols:
        op.drop_column("status_updates", "viewers")

    invite_cols = {c["name"] for c in inspector.get_columns("user_invites")}
    if "email_sent_at" in invite_cols:
        op.drop_column("user_invites", "email_sent_at")
    if "email_error" in invite_cols:
        op.drop_column("user_invites", "email_error")
