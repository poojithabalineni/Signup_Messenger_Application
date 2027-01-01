import hashlib
import re
import secrets
import pyotp
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.database import get_db
from app.email_service import send_account_recovery_email, send_otp_email, send_password_reset_email
from app.models import (
    AccountRecoveryCode,
    AccountRecoveryRequest,
    Conversation,
    EmailOTP,
    LoginAttempt,
    PasswordResetToken,
    RefreshToken,
    User,
    WebSocketTicket,
    TotpCredential,
    BackupRecoveryCode,
)
from app.schemas import (
    AuthResponse,
    ForgotPasswordRequest,
    ForgotPasswordVerifyOTPRequest,
    LoginRequest,
    LogoutRequest,
    OTPResponse,
    RecoveryCompleteRequest,
    RecoveryInitiateRequest,
    RecoveryVerifyRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    SendOTPRequest,
    UsernameCheckResponse,
    VerifyOTPRequest,
)
from app.security import (
    create_access_token,
    create_refresh_token,
    get_current_user,
    hash_password,
    revoke_all_user_refresh_tokens,
    revoke_refresh_token,
    rotate_refresh_token,
    verify_password,
)
from app.utils import parse_uuid, public_user

router = APIRouter(prefix="/api/auth", tags=["AUTHENTICATION"])

USERNAME_REGEX = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
MAX_OTP_ATTEMPTS = 5


def _hash_otp(email: str, otp: str) -> str:
    return hashlib.sha256(f"{email.lower()}:{otp}".encode("utf-8")).hexdigest()


@router.get("/check-username", response_model=UsernameCheckResponse, summary="Check username availability")
async def check_username(
    username: str = Query(..., min_length=3, max_length=30),
    db: AsyncSession = Depends(get_db),
):
    cleaned = username.strip()
    if not USERNAME_REGEX.match(cleaned):
        return {
            "username": cleaned,
            "available": False,
            "message": "Username must be 3–30 characters using letters, numbers, dots, dashes, or underscores.",
        }

    result = await db.execute(select(User).where(func.lower(User.username) == cleaned.lower()))
    existing = result.scalar_one_or_none()
    if existing:
        return {
            "username": cleaned,
            "available": False,
            "message": "Username is already taken.",
        }
    return {
        "username": cleaned,
        "available": True,
        "message": "Username is available.",
    }


async def _enforce_rate_limit(
    db: AsyncSession,
    key: str,
    max_attempts: int,
    window_seconds: int,
    code: str,
    message: str,
) -> None:
    """DB-backed sliding-window rate limiter shared across workers."""
    now = datetime.now(timezone.utc)
    row = (await db.execute(select(LoginAttempt).where(LoginAttempt.attempt_key == key))).scalar_one_or_none()
    if row and row.locked_until and row.locked_until > now:
        rem = int((row.locked_until - now).total_seconds()) + 1
        raise HTTPException(status_code=429, headers={"Retry-After": str(rem)}, detail={"code": code, "message": message})
    window = timedelta(seconds=window_seconds)
    if not row:
        row = LoginAttempt(attempt_key=key, failed_attempts=1, first_failed_at=now, locked_until=None, updated_at=now)
        db.add(row)
    else:
        if not row.first_failed_at or (now - row.first_failed_at) > window:
            row.failed_attempts = 0
            row.first_failed_at = now
            row.locked_until = None
        row.failed_attempts += 1
        row.updated_at = now
    if row.failed_attempts > max_attempts:
        row.locked_until = now + window
        await db.commit()
        raise HTTPException(status_code=429, headers={"Retry-After": str(window_seconds)}, detail={"code": code, "message": message})
    await db.commit()


@router.post("/send-otp", response_model=OTPResponse, summary="Send email verification OTP")
async def send_otp(payload: SendOTPRequest, request: Request = None, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()
    await _enforce_rate_limit(
        db,
        f"otp_ip:{_client_ip(request)}",
        max_attempts=10,
        window_seconds=300,
        code="RATE_LIMITED",
        message="Too many OTP requests. Please try again later.",
    )

    existing_user = await db.execute(select(User).where(func.lower(User.email) == email))
    if existing_user.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail={"code": "EMAIL_ALREADY_REGISTERED", "message": "This email address is already registered"},
        )

    now = datetime.now(timezone.utc)
    latest_result = await db.execute(
        select(EmailOTP)
        .where(EmailOTP.email == email, EmailOTP.purpose == "signup", EmailOTP.consumed_at.is_(None))
        .order_by(EmailOTP.created_at.desc())
        .limit(1)
    )
    latest = latest_result.scalar_one_or_none()
    if latest:
        elapsed = (now - latest.created_at).total_seconds()
        if elapsed < settings.otp_resend_cooldown_seconds:
            remaining = int(settings.otp_resend_cooldown_seconds - elapsed) + 1
            raise HTTPException(
                status_code=429,
                detail={
                    "code": "OTP_COOLDOWN",
                    "message": f"Please wait {remaining} seconds before requesting another OTP.",
                },
            )

    otp_code = f"{secrets.randbelow(1000000):06d}"
    await send_otp_email(email, otp_code)

    otp_record = EmailOTP(
        email=email,
        purpose="signup",
        otp_hash=_hash_otp(email, otp_code),
        expires_at=now + timedelta(minutes=settings.otp_expire_minutes),
        attempts=0,
        created_at=now,
    )
    db.add(otp_record)
    await db.commit()

    return {
        "message": f"Verification code sent to {email}",
        "email": email,
        "expires_in_seconds": settings.otp_expire_minutes * 60,
        "resend_cooldown_seconds": settings.otp_resend_cooldown_seconds,
    }


@router.post("/verify-otp", response_model=OTPResponse, summary="Verify email OTP")
async def verify_otp(payload: VerifyOTPRequest, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()
    now = datetime.now(timezone.utc)

    latest_result = await db.execute(
        select(EmailOTP)
        .where(EmailOTP.email == email, EmailOTP.purpose == "signup", EmailOTP.consumed_at.is_(None))
        .order_by(EmailOTP.created_at.desc())
        .limit(1)
    )
    record = latest_result.scalar_one_or_none()
    if not record:
        raise HTTPException(
            status_code=400,
            detail={"code": "OTP_NOT_FOUND", "message": "No active OTP found for this email. Please request a new code."},
        )

    if record.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail={"code": "OTP_EXPIRED", "message": "Verification code has expired. Please request a new code."},
        )

    if record.attempts >= MAX_OTP_ATTEMPTS:
        raise HTTPException(
            status_code=429,
            detail={"code": "OTP_MAX_ATTEMPTS", "message": "Too many invalid OTP attempts. Please request a new code."},
        )

    if record.otp_hash != _hash_otp(email, payload.otp):
        record.attempts += 1
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_OTP", "message": "Invalid verification code. Please check and try again."},
        )

    record.verified_at = now
    await db.commit()
    return {
        "message": "Email verified successfully",
        "email": email,
        "verified": True,
    }


@router.post("/register", response_model=RegisterResponse, status_code=201, summary="Register a new user")
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """Create an account after verifying email OTP, unique username, and unique email."""
    email = str(payload.email).lower().strip()
    username = payload.username.strip()

    existing_email = await db.execute(select(User).where(func.lower(User.email) == email))
    if existing_email.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail={"code": "DUPLICATE_EMAIL", "message": "Email address is already registered"},
        )

    existing_username = await db.execute(select(User).where(func.lower(User.username) == username.lower()))
    if existing_username.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail={"code": "DUPLICATE_USERNAME", "message": "Username is already taken"},
        )

    now = datetime.now(timezone.utc)
    otp_result = await db.execute(
        select(EmailOTP)
        .where(
            EmailOTP.email == email,
            EmailOTP.purpose == "signup",
            EmailOTP.verified_at.is_not(None),
            EmailOTP.consumed_at.is_(None),
        )
        .order_by(EmailOTP.verified_at.desc())
        .limit(1)
    )
    verified_otp = otp_result.scalar_one_or_none()
    if not verified_otp or verified_otp.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "EMAIL_NOT_VERIFIED",
                "message": "Please verify your email address with a valid OTP before completing registration.",
            },
        )

    full_name = f"{payload.first_name} {payload.last_name}".strip()
    user = User(
        first_name=payload.first_name,
        last_name=payload.last_name,
        full_name=full_name,
        username=username,
        email=email,
        email_verified=True,
        password_hash=hash_password(payload.password),
        security_question=payload.security_question,
        security_answer_hash=hash_password(payload.security_answer.lower()),
        profile_picture=None,
        status="offline",
        last_seen=now,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    verified_otp.consumed_at = now
    await db.commit()
    await db.refresh(user)

    return {
        "message": "User registered successfully",
        "user": public_user(user, include_email=True),
    }


def _client_ip(request: Optional[Request]) -> str:
    if not request:
        return "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64] or "unknown"
    return (request.client.host if request.client else "unknown")[:64]


def _format_wait_time(seconds: int) -> str:
    if seconds >= 60:
        mins = (seconds + 59) // 60
        return f"{mins} minute{'s' if mins != 1 else ''}"
    return f"{seconds} second{'s' if seconds != 1 else ''}"


async def _check_login_rate_limit(db: AsyncSession, keys: list[str], now: datetime) -> None:
    rows = (
        await db.execute(select(LoginAttempt).where(LoginAttempt.attempt_key.in_(keys)))
    ).scalars().all()
    max_remaining = 0
    for row in rows:
        if row.locked_until and row.locked_until > now:
            rem = int((row.locked_until - now).total_seconds()) + 1
            if rem > max_remaining:
                max_remaining = rem
    if max_remaining > 0:
        raise HTTPException(
            status_code=429,
            headers={"Retry-After": str(max_remaining)},
            detail={
                "code": "LOGIN_RATE_LIMITED",
                "message": f"Too many failed login attempts. Please try again in {_format_wait_time(max_remaining)}.",
            },
        )


async def _record_failed_login(db: AsyncSession, keys: list[str], now: datetime) -> Optional[int]:
    existing_rows = (
        await db.execute(select(LoginAttempt).where(LoginAttempt.attempt_key.in_(keys)))
    ).scalars().all()
    by_key = {row.attempt_key: row for row in existing_rows}
    window = timedelta(seconds=settings.login_attempt_window_seconds)
    lock_duration = timedelta(seconds=settings.login_lockout_seconds)
    locked_seconds: Optional[int] = None

    for key in keys:
        row = by_key.get(key)
        if not row:
            row = LoginAttempt(
                attempt_key=key,
                failed_attempts=1,
                first_failed_at=now,
                locked_until=None,
                updated_at=now,
            )
            db.add(row)
        else:
            if row.locked_until and row.locked_until <= now:
                row.failed_attempts = 0
                row.first_failed_at = now
                row.locked_until = None
            elif not row.first_failed_at or (now - row.first_failed_at) > window:
                row.failed_attempts = 0
                row.first_failed_at = now
            row.failed_attempts += 1
            row.updated_at = now

        if row.failed_attempts >= settings.login_max_attempts:
            row.locked_until = now + lock_duration
            locked_seconds = settings.login_lockout_seconds

    await db.commit()
    return locked_seconds


async def _clear_login_attempts(db: AsyncSession, keys: list[str]) -> None:
    await db.execute(delete(LoginAttempt).where(LoginAttempt.attempt_key.in_(keys)))


@router.post("/login", response_model=AuthResponse, summary="Authenticate a user")
async def login(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Authenticate with an email or username and issue access and refresh tokens."""
    identifier = payload.email_or_username.strip().lower()
    now = datetime.now(timezone.utc)
    ip_addr = _client_ip(request)
    rate_keys = [f"id:{identifier}", f"ip:{ip_addr}"]

    await _check_login_rate_limit(db, rate_keys, now)

    result = await db.execute(
        select(User).where(
            or_(
                func.lower(User.email) == identifier,
                func.lower(User.username) == identifier,
            )
        )
    )
    user = result.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        locked_for = await _record_failed_login(db, rate_keys, now)
        if locked_for:
            raise HTTPException(
                status_code=429,
                headers={"Retry-After": str(locked_for)},
                detail={
                    "code": "LOGIN_RATE_LIMITED",
                    "message": f"Too many failed login attempts. Please try again in {_format_wait_time(locked_for)}.",
                },
            )
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email/username or password"},
        )

    totp = (await db.execute(select(TotpCredential).where(TotpCredential.user_id == user.id, TotpCredential.enabled.is_(True)))).scalar_one_or_none()
    if totp:
        backup_valid = False
        if payload.backup_code:
            code_hash = hashlib.sha256(payload.backup_code.strip().upper().encode()).hexdigest()
            backup = (await db.execute(select(BackupRecoveryCode).where(
                BackupRecoveryCode.user_id == user.id,
                BackupRecoveryCode.code_hash == code_hash,
                BackupRecoveryCode.used_at.is_(None),
            ))).scalar_one_or_none()
            if backup:
                backup.used_at = now
                backup_valid = True
        if not payload.totp_code and not backup_valid:
            raise HTTPException(
                status_code=403,
                detail={"code": "TOTP_REQUIRED", "message": "Enter your authenticator code to complete sign-in."},
            )
        if not backup_valid:
            from app.routers.auth_methods import _totp_fernet
            secret = _totp_fernet().decrypt(totp.secret_encrypted.encode()).decode()
            if not pyotp.TOTP(secret).verify(payload.totp_code, valid_window=1):
                raise HTTPException(
                    status_code=401,
                    detail={"code": "INVALID_TOTP", "message": "Invalid authenticator code."},
                )

    await _clear_login_attempts(db, rate_keys)
    user.status = "online"
    user.last_seen = now
    await db.commit()
    await db.refresh(user)

    access = create_access_token(str(user.id))
    user_agent = request.headers.get("user-agent") if request else None
    refresh = await create_refresh_token(db, str(user.id), user_agent=user_agent, ip_address=ip_addr)
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "user": public_user(user, include_email=True),
    }


@router.post("/refresh", summary="Rotate refresh token and generate a new access token")
async def refresh(payload: RefreshRequest, request: Request = None, db: AsyncSession = Depends(get_db)):
    ip_addr = _client_ip(request)
    await _enforce_rate_limit(
        db,
        f"refresh_ip:{ip_addr}",
        max_attempts=30,
        window_seconds=60,
        code="RATE_LIMITED",
        message="Too many token refresh requests. Please slow down.",
    )
    user_agent = request.headers.get("user-agent") if request else None
    access, new_refresh, _ = await rotate_refresh_token(
        db, payload.refresh_token, user_agent=user_agent, ip_address=ip_addr
    )
    return {
        "access_token": access,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
    }


@router.get("/sessions", summary="List active sessions for the current user")
async def list_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(RefreshToken)
            .where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > now,
            )
            .order_by(RefreshToken.last_used_at.desc(), RefreshToken.created_at.desc())
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": row.id,
                "user_agent": row.user_agent or "Unknown device",
                "ip_address": row.ip_address or "Unknown",
                "created_at": row.created_at,
                "last_used_at": row.last_used_at or row.created_at,
                "expires_at": row.expires_at,
            }
            for row in rows
        ]
    }


@router.delete("/sessions/{session_id}", summary="Revoke a specific session")
async def revoke_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = parse_uuid(session_id, "session_id")
    row = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.id == sid, RefreshToken.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "SESSION_NOT_FOUND", "message": "Session not found"})
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        await db.commit()
    return {"message": "Session revoked", "session_id": sid}


@router.delete("/sessions", summary="Log out from all active sessions")
async def revoke_all_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await revoke_all_user_refresh_tokens(db, user.id)
    await db.commit()
    return {"message": "All sessions have been signed out"}


@router.post("/ws-ticket", summary="Issue a short-lived single-use WebSocket ticket")
async def issue_ws_ticket(
    conversation_id: str = Query(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv_id = parse_uuid(conversation_id, "conversation_id")
    conv = (await db.execute(select(Conversation).where(Conversation.id == conv_id))).scalar_one_or_none()
    if not conv or user.id not in {str(p) for p in (conv.participants or [])}:
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "You are not a participant in this conversation"},
        )
    now = datetime.now(timezone.utc)
    raw_ticket = secrets.token_urlsafe(32)
    ticket_hash = hashlib.sha256(raw_ticket.encode()).hexdigest()
    db.add(
        WebSocketTicket(
            user_id=user.id,
            conversation_id=conv_id,
            ticket_hash=ticket_hash,
            expires_at=now + timedelta(seconds=settings.ws_ticket_ttl_seconds),
            created_at=now,
        )
    )
    await db.commit()
    return {
        "ticket": raw_ticket,
        "expires_in_seconds": settings.ws_ticket_ttl_seconds,
    }


@router.post("/logout", summary="Revoke the refresh token")
async def logout(
    payload: LogoutRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await revoke_refresh_token(db, payload.refresh_token)
    user.status = "offline"
    user.last_seen = datetime.now(timezone.utc)
    await db.commit()
    response.delete_cookie("lan_refresh_token", path="/api/auth")
    return {"message": "Logged out successfully"}


def _mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        masked_local = local[0] + "*" * max(1, len(local) - 1)
    else:
        masked_local = local[0] + "*" * (len(local) - 2) + local[-1]
    return f"{masked_local}@{domain}"


@router.post("/forgot-password", summary="Request a password reset OTP")
async def forgot_password(payload: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()
    now = datetime.now(timezone.utc)
    user = (await db.execute(select(User).where(func.lower(User.email) == email))).scalar_one_or_none()
    if user:
        latest = (
            await db.execute(
                select(PasswordResetToken)
                .where(PasswordResetToken.email == email, PasswordResetToken.used_at.is_(None))
                .order_by(PasswordResetToken.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if latest:
            elapsed = (now - latest.created_at).total_seconds()
            if elapsed < settings.otp_resend_cooldown_seconds:
                remaining = int(settings.otp_resend_cooldown_seconds - elapsed) + 1
                raise HTTPException(
                    status_code=429,
                    detail={
                        "code": "RESET_COOLDOWN",
                        "message": f"Please wait {remaining} seconds before requesting another reset code.",
                    },
                )

        otp_code = f"{secrets.randbelow(1000000):06d}"
        await send_password_reset_email(email, otp_code)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                email=email,
                otp_hash=_hash_otp(email, otp_code),
                expires_at=now + timedelta(minutes=settings.otp_expire_minutes),
                attempts=0,
                created_at=now,
            )
        )
        await db.commit()

    return {
        "message": "If an account with that email exists, a password reset code has been sent.",
        "email": email,
        "expires_in_seconds": settings.otp_expire_minutes * 60,
        "resend_cooldown_seconds": settings.otp_resend_cooldown_seconds,
    }


@router.post("/forgot-password/verify-otp", summary="Verify password reset OTP")
async def forgot_password_verify_otp(payload: ForgotPasswordVerifyOTPRequest, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()
    now = datetime.now(timezone.utc)
    record = (
        await db.execute(
            select(PasswordResetToken)
            .where(PasswordResetToken.email == email, PasswordResetToken.used_at.is_(None))
            .order_by(PasswordResetToken.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if not record:
        raise HTTPException(
            status_code=400,
            detail={"code": "RESET_OTP_NOT_FOUND", "message": "No active password reset code found. Please request a new one."},
        )
    if record.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail={"code": "RESET_OTP_EXPIRED", "message": "Password reset code has expired. Please request a new one."},
        )
    if record.attempts >= MAX_OTP_ATTEMPTS:
        raise HTTPException(
            status_code=429,
            detail={"code": "RESET_MAX_ATTEMPTS", "message": "Too many invalid attempts. Please request a new reset code."},
        )
    if record.otp_hash != _hash_otp(email, payload.otp):
        record.attempts += 1
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_OTP", "message": "Invalid verification code. Please check and try again."},
        )

    reset_token = secrets.token_urlsafe(32)
    record.verified_at = now
    record.reset_token_hash = hashlib.sha256(reset_token.encode()).hexdigest()
    await db.commit()
    return {
        "verified": True,
        "reset_token": reset_token,
        "message": "Verification code confirmed. You can now set a new password.",
    }


@router.post("/reset-password", summary="Reset password using verified reset token")
async def reset_password(payload: ResetPasswordRequest, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()
    now = datetime.now(timezone.utc)
    token_hash = hashlib.sha256(payload.reset_token.encode()).hexdigest()

    record = (
        await db.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.email == email,
                PasswordResetToken.reset_token_hash == token_hash,
                PasswordResetToken.verified_at.is_not(None),
                PasswordResetToken.used_at.is_(None),
            )
        )
    ).scalar_one_or_none()

    if not record or record.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_RESET_TOKEN", "message": "Reset session is invalid or expired. Please start again."},
        )

    user = (await db.execute(select(User).where(User.id == record.user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found"})

    user.password_hash = hash_password(payload.new_password)
    user.updated_at = now
    record.used_at = now
    await revoke_all_user_refresh_tokens(db, user.id)
    await _clear_login_attempts(db, [f"id:{user.email.lower()}", f"id:{user.username.lower()}"])
    await db.commit()
    return {"message": "Password reset successfully. All previous sessions have been signed out."}


@router.post("/recovery/initiate", summary="Initiate account recovery")
async def initiate_account_recovery(payload: RecoveryInitiateRequest, db: AsyncSession = Depends(get_db)):
    identifier = payload.identifier.strip().lower()
    now = datetime.now(timezone.utc)
    user = (
        await db.execute(
            select(User).where(
                or_(func.lower(User.email) == identifier, func.lower(User.username) == identifier)
            )
        )
    ).scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=404,
            detail={"code": "ACCOUNT_NOT_FOUND", "message": "No account matched that email or username."},
        )

    latest = (
        await db.execute(
            select(AccountRecoveryRequest)
            .where(AccountRecoveryRequest.user_id == user.id, AccountRecoveryRequest.completed_at.is_(None))
            .order_by(AccountRecoveryRequest.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest and (now - latest.created_at).total_seconds() < settings.otp_resend_cooldown_seconds:
        remaining = int(settings.otp_resend_cooldown_seconds - (now - latest.created_at).total_seconds()) + 1
        raise HTTPException(
            status_code=429,
            detail={"code": "RECOVERY_COOLDOWN", "message": f"Please wait {remaining} seconds before retrying."},
        )

    email_code = f"{secrets.randbelow(1000000):06d}"
    await send_account_recovery_email(user.email, email_code)

    recovery_req = AccountRecoveryRequest(
        user_id=user.id,
        email=user.email.lower(),
        email_code_hash=_hash_otp(user.email, email_code),
        status="pending",
        attempts=0,
        expires_at=now + timedelta(minutes=settings.otp_expire_minutes),
        created_at=now,
    )
    db.add(recovery_req)
    await db.commit()
    await db.refresh(recovery_req)

    return {
        "recovery_id": recovery_req.id,
        "status": recovery_req.status,
        "email_masked": _mask_email(user.email),
        "security_question": user.security_question,
        "expires_in_seconds": settings.otp_expire_minutes * 60,
        "message": f"Recovery verification code sent to {_mask_email(user.email)}.",
    }


@router.post("/recovery/verify", summary="Verify account recovery ownership")
async def verify_account_recovery(payload: RecoveryVerifyRequest, db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    recovery_req = (
        await db.execute(select(AccountRecoveryRequest).where(AccountRecoveryRequest.id == payload.recovery_id))
    ).scalar_one_or_none()
    if not recovery_req or recovery_req.completed_at is not None:
        raise HTTPException(
            status_code=400,
            detail={"code": "RECOVERY_NOT_FOUND", "message": "Recovery session was not found or is already completed."},
        )
    if recovery_req.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail={"code": "RECOVERY_EXPIRED", "message": "Recovery session has expired. Please start again."},
        )
    if recovery_req.attempts >= MAX_OTP_ATTEMPTS or recovery_req.status == "locked":
        recovery_req.status = "locked"
        await db.commit()
        raise HTTPException(
            status_code=429,
            detail={"code": "RECOVERY_LOCKED", "message": "Too many failed recovery attempts. Please start a new recovery request."},
        )

    user = (await db.execute(select(User).where(User.id == recovery_req.user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found"})

    if recovery_req.email_code_hash != _hash_otp(user.email, payload.email_code):
        recovery_req.attempts += 1
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_EMAIL_CODE", "message": "Invalid email verification code."},
        )

    second_factor_ok = False
    if payload.recovery_code and payload.recovery_code.strip():
        normalized_code = payload.recovery_code.strip().upper()
        code_hash = hashlib.sha256(f"{user.id}:{normalized_code}".encode("utf-8")).hexdigest()
        code_row = (
            await db.execute(
                select(AccountRecoveryCode).where(
                    AccountRecoveryCode.user_id == user.id,
                    AccountRecoveryCode.code_hash == code_hash,
                    AccountRecoveryCode.used_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if code_row:
            code_row.used_at = now
            second_factor_ok = True
    elif payload.security_answer and payload.security_answer.strip() and user.security_answer_hash:
        if verify_password(payload.security_answer.strip().lower(), user.security_answer_hash):
            second_factor_ok = True

    if not second_factor_ok:
        recovery_req.attempts += 1
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_RECOVERY_VERIFICATION", "message": "Security answer or backup recovery code is incorrect."},
        )

    recovery_token = secrets.token_urlsafe(32)
    recovery_req.status = "verified"
    recovery_req.verified_at = now
    recovery_req.recovery_token_hash = hashlib.sha256(recovery_token.encode()).hexdigest()

    # Revoke all active refresh sessions and clear login lockouts immediately upon verified recovery
    await revoke_all_user_refresh_tokens(db, user.id)
    await _clear_login_attempts(db, [f"id:{user.email.lower()}", f"id:{user.username.lower()}"])
    await db.commit()

    return {
        "verified": True,
        "status": "verified",
        "recovery_token": recovery_token,
        "username": user.username,
        "email": _mask_email(user.email),
        "message": "Ownership verified. Existing sessions have been signed out and any login lockouts cleared.",
    }


@router.post("/recovery/complete", summary="Complete account recovery")
async def complete_account_recovery(payload: RecoveryCompleteRequest, db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    token_hash = hashlib.sha256(payload.recovery_token.encode()).hexdigest()
    recovery_req = (
        await db.execute(
            select(AccountRecoveryRequest).where(
                AccountRecoveryRequest.recovery_token_hash == token_hash,
                AccountRecoveryRequest.status == "verified",
                AccountRecoveryRequest.completed_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not recovery_req or recovery_req.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_RECOVERY_TOKEN", "message": "Recovery token is invalid or expired."},
        )

    user = (await db.execute(select(User).where(User.id == recovery_req.user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found"})

    if not payload.unlock_only and payload.new_password:
        user.password_hash = hash_password(payload.new_password)
        user.updated_at = now
        await revoke_all_user_refresh_tokens(db, user.id)

    recovery_req.status = "completed"
    recovery_req.completed_at = now
    await db.commit()
    return {
        "status": "completed",
        "message": "Account recovery complete. You can now sign in.",
    }
