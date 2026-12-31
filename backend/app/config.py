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
    app_name = os.getenv("APP_NAME", "LAN Messenger")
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
    max_upload_size = int(os.getenv("MAX_UPLOAD_SIZE", str(50 * 1024 * 1024)))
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


settings = Settings()
settings.upload_dir.mkdir(parents=True, exist_ok=True)
