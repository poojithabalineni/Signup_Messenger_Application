import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def _normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


class Settings:
    app_name = os.getenv("APP_NAME", "Ocnora Connect")
    database_url = _normalize_database_url(
        os.getenv("DATABASE_URL", "postgresql+psycopg://localhost:5432/lan_messenger")
    )
    jwt_secret = os.getenv("JWT_SECRET", "change-this-secret")
    jwt_algorithm = os.getenv("JWT_ALGORITHM", "HS256")
    jwt_issuer = os.getenv("JWT_ISSUER", "lan-messenger")
    jwt_audience = os.getenv("JWT_AUDIENCE", "lan-messenger-client")
    access_token_minutes = int(os.getenv("ACCESS_TOKEN_MINUTES", "30"))
    refresh_token_days = int(os.getenv("REFRESH_TOKEN_DAYS", "30"))
    ws_ticket_ttl_seconds = int(os.getenv("WS_TICKET_TTL_SECONDS", "60"))
    upload_dir = Path(os.getenv("UPLOAD_DIR", "./uploads"))
    if not upload_dir.is_absolute():
        upload_dir = Path(__file__).resolve().parents[1] / upload_dir
    max_upload_size = int(os.getenv("MAX_UPLOAD_SIZE", str(100 * 1024 * 1024)))
    max_voice_size = int(os.getenv("MAX_VOICE_SIZE", str(25 * 1024 * 1024)))
    max_profile_picture_size = int(os.getenv("MAX_PROFILE_PICTURE_SIZE", str(5 * 1024 * 1024)))
    user_storage_quota_bytes = int(os.getenv("USER_STORAGE_QUOTA_BYTES", str(500 * 1024 * 1024)))
    cors_origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if x.strip()]

    # SMTP Email Configuration for OTP verification
    smtp_host = os.getenv("SMTP_HOST", "")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_username = os.getenv("SMTP_USERNAME", "")
    smtp_password = os.getenv("SMTP_PASSWORD", "")
    smtp_from_email = os.getenv("SMTP_FROM_EMAIL", "") or os.getenv("SMTP_USERNAME", "")
    smtp_use_tls = os.getenv("SMTP_USE_TLS", "true").lower() in ("1", "true", "yes")
    otp_expire_minutes = int(os.getenv("OTP_EXPIRE_MINUTES", "10"))
    otp_resend_cooldown_seconds = int(os.getenv("OTP_RESEND_COOLDOWN_SECONDS", "30"))

    # Login Rate Limiting Configuration
    login_max_attempts = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
    login_lockout_seconds = int(os.getenv("LOGIN_LOCKOUT_SECONDS", "900"))
    login_attempt_window_seconds = int(os.getenv("LOGIN_ATTEMPT_WINDOW_SECONDS", "900"))

    # Optional External AI Provider Configuration (provider-independent OpenAI-compatible interface)
    llm_base_url = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    llm_api_key = os.getenv("LLM_API_KEY", "").strip()
    llm_model = os.getenv("LLM_MODEL", "").strip()
    llm_timeout_seconds = float(os.getenv("LLM_TIMEOUT_SECONDS", "20"))

    # WebRTC ICE (STUN / TURN) Configuration
    stun_urls = [x.strip() for x in os.getenv("STUN_URLS", "stun:stun.l.google.com:19302,stun:stun1.l.google.com:19302").split(",") if x.strip()]
    turn_url = os.getenv("TURN_URL", "").strip()
    turn_username = os.getenv("TURN_USERNAME", "").strip()
    turn_credential = os.getenv("TURN_CREDENTIAL", "").strip()
    call_ring_timeout_seconds = int(os.getenv("CALL_RING_TIMEOUT_SECONDS", "45"))

    # Google OAuth 2.0 / OpenID Connect (client secret MUST remain backend-only)
    google_client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    google_client_secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    google_redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    lan_public_url = os.getenv("LAN_PUBLIC_URL", "").strip().rstrip("/")

    # Apple / Microsoft / GitHub OAuth
    apple_client_id = os.getenv("APPLE_CLIENT_ID", "").strip()
    apple_team_id = os.getenv("APPLE_TEAM_ID", "").strip()
    apple_key_id = os.getenv("APPLE_KEY_ID", "").strip()
    apple_private_key = os.getenv("APPLE_PRIVATE_KEY", "").replace("\\n", "\n").strip()
    apple_redirect_uri = os.getenv("APPLE_REDIRECT_URI", "").strip()
    microsoft_client_id = os.getenv("MICROSOFT_CLIENT_ID", "").strip()
    microsoft_client_secret = os.getenv("MICROSOFT_CLIENT_SECRET", "").strip()
    microsoft_tenant = os.getenv("MICROSOFT_TENANT", "common").strip()
    microsoft_redirect_uri = os.getenv("MICROSOFT_REDIRECT_URI", "").strip()
    github_client_id = os.getenv("GITHUB_CLIENT_ID", "").strip()
    github_client_secret = os.getenv("GITHUB_CLIENT_SECRET", "").strip()
    github_redirect_uri = os.getenv("GITHUB_REDIRECT_URI", "").strip()

    # SMS provider
    twilio_account_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    twilio_auth_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    twilio_verify_service_sid = os.getenv("TWILIO_VERIFY_SERVICE_SID", "").strip()

    # WebAuthn / passkeys
    webauthn_rp_id = os.getenv("WEBAUTHN_RP_ID", "").strip()
    webauthn_rp_name = os.getenv("WEBAUTHN_RP_NAME", "Acnora Connect").strip()
    webauthn_origin = os.getenv("WEBAUTHN_ORIGIN", "").strip()

    # TOTP / encryption
    totp_issuer = os.getenv("TOTP_ISSUER", "Acnora Connect").strip()
    totp_encryption_key = os.getenv("TOTP_ENCRYPTION_KEY", jwt_secret).strip()


settings = Settings()
settings.upload_dir.mkdir(parents=True, exist_ok=True)
