"""Add user_device_keys table for E2EE public key registry (ECDH P-256 JWKs)."""

from alembic import op

revision = "0010_e2ee_keys"
down_revision = "0009_chat_lock"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_device_keys (
            id VARCHAR(36) PRIMARY KEY,
            user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            device_id VARCHAR(64) NOT NULL,
            public_key_jwk JSON NOT NULL,
            fingerprint VARCHAR(128) NOT NULL,
            revoked_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_user_device_key UNIQUE (user_id, device_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_device_keys_user_id ON user_device_keys (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS user_device_keys")
