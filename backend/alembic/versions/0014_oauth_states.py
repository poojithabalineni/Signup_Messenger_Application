"""Create oauth_states table for Google OAuth 2.0 / OIDC Authorization Code flow with PKCE."""

from alembic import op
import sqlalchemy as sa

revision = "0014_oauth_states"
down_revision = "0013_google_oauth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "oauth_states" not in inspector.get_table_names():
        op.create_table(
            "oauth_states",
            sa.Column("state", sa.String(length=128), nullable=False),
            sa.Column("nonce", sa.String(length=128), nullable=False),
            sa.Column("code_verifier", sa.String(length=128), nullable=False),
            sa.Column("redirect_uri", sa.String(length=500), nullable=False),
            sa.Column("frontend_origin", sa.String(length=255), nullable=False),
            sa.Column("intent", sa.String(length=20), nullable=False, server_default="login"),
            sa.Column("ticket_hash", sa.String(length=64), nullable=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
            sa.Column("is_new_user", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("state"),
        )
        op.create_index("ix_oauth_states_ticket_hash", "oauth_states", ["ticket_hash"], unique=True)
        op.create_index("ix_oauth_states_expires_at", "oauth_states", ["expires_at"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "oauth_states" in inspector.get_table_names():
        op.drop_table("oauth_states")
