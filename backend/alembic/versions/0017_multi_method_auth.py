"""Add PostgreSQL tables for multi-method authentication."""

from alembic import op
import sqlalchemy as sa

revision = "0017_multi_method_auth"
down_revision = "0016_chat_swipe_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_number VARCHAR(32)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_phone_number ON users (phone_number)")
    op.execute("ALTER TABLE email_otps ADD COLUMN IF NOT EXISTS purpose VARCHAR(32) NOT NULL DEFAULT 'signup'")

    oauth_cols = {c["name"] for c in inspector.get_columns("oauth_states")}
    if "provider" not in oauth_cols:
        op.add_column("oauth_states", sa.Column("provider", sa.String(length=32), nullable=False, server_default="google"))

    tables = set(inspector.get_table_names())

    if "auth_provider_identities" not in tables:
        op.create_table(
            "auth_provider_identities",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("provider_subject", sa.String(255), nullable=False),
            sa.Column("email", sa.String(255), nullable=True),
            sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("provider", "provider_subject", name="uq_auth_provider_subject"),
            sa.UniqueConstraint("user_id", "provider", name="uq_auth_user_provider"),
        )
        op.create_index("ix_auth_provider_identities_user_id", "auth_provider_identities", ["user_id"])
        op.create_index("ix_auth_provider_identities_provider", "auth_provider_identities", ["provider"])

    if "phone_credentials" not in tables:
        op.create_table(
            "phone_credentials",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("e164_phone", sa.String(32), nullable=False, unique=True),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_phone_credentials_user_id", "phone_credentials", ["user_id"])
        op.create_index("ix_phone_credentials_e164_phone", "phone_credentials", ["e164_phone"], unique=True)

    if "phone_otps" not in tables:
        op.create_table(
            "phone_otps",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("e164_phone", sa.String(32), nullable=False),
            sa.Column("provider_verification_sid", sa.String(128), nullable=True),
            sa.Column("otp_hash", sa.String(128), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_phone_otps_e164_phone", "phone_otps", ["e164_phone"])

    if "passwordless_tokens" not in tables:
        op.create_table(
            "passwordless_tokens",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_passwordless_tokens_email", "passwordless_tokens", ["email"])
        op.create_index("ix_passwordless_tokens_token_hash", "passwordless_tokens", ["token_hash"], unique=True)

    if "passkey_credentials" not in tables:
        op.create_table(
            "passkey_credentials",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("credential_id", sa.String(512), nullable=False),
            sa.Column("public_key", sa.Text(), nullable=False),
            sa.Column("sign_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("transports", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
            sa.Column("name", sa.String(100), nullable=False, server_default="Passkey"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("credential_id", name="uq_passkey_credential_id"),
        )
        op.create_index("ix_passkey_credentials_user_id", "passkey_credentials", ["user_id"])

    if "totp_credentials" not in tables:
        op.create_table(
            "totp_credentials",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("secret_encrypted", sa.String(512), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("enabled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", name="uq_totp_user"),
        )
        op.create_index("ix_totp_credentials_user_id", "totp_credentials", ["user_id"], unique=True)

    if "backup_recovery_codes" not in tables:
        op.create_table(
            "backup_recovery_codes",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("code_hash", sa.String(128), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("user_id", "code_hash", name="uq_backup_code_hash"),
        )
        op.create_index("ix_backup_recovery_codes_user_id", "backup_recovery_codes", ["user_id"])

    if "login_history" not in tables:
        op.create_table(
            "login_history",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("outcome", sa.String(32), nullable=False),
            sa.Column("ip_address", sa.String(64), nullable=True),
            sa.Column("user_agent", sa.String(255), nullable=True),
            sa.Column("suspicious", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("reason", sa.String(255), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_login_history_user_id", "login_history", ["user_id"])
        op.create_index("ix_login_history_provider", "login_history", ["provider"])
        op.create_index("ix_login_history_outcome", "login_history", ["outcome"])
        op.create_index("ix_login_history_suspicious", "login_history", ["suspicious"])
        op.create_index("ix_login_history_created_at", "login_history", ["created_at"])

    if "passkey_challenges" not in tables:
        op.create_table(
            "passkey_challenges",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
            sa.Column("challenge_hash", sa.String(128), nullable=False, unique=True),
            sa.Column("mode", sa.String(20), nullable=False),
            sa.Column("rp_id", sa.String(255), nullable=False),
            sa.Column("origin", sa.String(255), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_passkey_challenges_user_id", "passkey_challenges", ["user_id"])
        op.create_index("ix_passkey_challenges_challenge_hash", "passkey_challenges", ["challenge_hash"], unique=True)

    if "trusted_devices" not in tables:
        op.create_table(
            "trusted_devices",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("device_fingerprint_hash", sa.String(128), nullable=False),
            sa.Column("device_name", sa.String(255), nullable=False),
            sa.Column("trusted_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_trusted_devices_user_id", "trusted_devices", ["user_id"])
        op.create_index("ix_trusted_devices_device_fingerprint_hash", "trusted_devices", ["device_fingerprint_hash"])


def downgrade() -> None:
    for table in ("trusted_devices", "login_history", "backup_recovery_codes", "totp_credentials", "passkey_challenges", "passkey_credentials", "passwordless_tokens", "phone_otps", "phone_credentials", "auth_provider_identities"):
        op.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')
    op.execute("DROP INDEX IF EXISTS ix_users_phone_number")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS phone_number")
    op.execute("ALTER TABLE oauth_states DROP COLUMN IF EXISTS provider")
