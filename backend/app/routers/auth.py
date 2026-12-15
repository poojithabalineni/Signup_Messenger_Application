import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.database import get_db
from app.email_service import send_otp_email
from app.models import EmailOTP, User
from app.schemas import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    OTPResponse,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    SendOTPRequest,
    UsernameCheckResponse,
    VerifyOTPRequest,
)
from app.security import (
    create_access_token,
    create_refresh_token,
    get_current_user,
    hash_password,
    revoke_refresh_token,
    validate_refresh_token,
    verify_password,
)
from app.utils import public_user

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


@router.post("/send-otp", response_model=OTPResponse, summary="Send email verification OTP")
async def send_otp(payload: SendOTPRequest, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()

    existing_user = await db.execute(select(User).where(func.lower(User.email) == email))
    if existing_user.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail={"code": "EMAIL_ALREADY_REGISTERED", "message": "This email address is already registered"},
        )

    now = datetime.now(timezone.utc)
    latest_result = await db.execute(
        select(EmailOTP)
        .where(EmailOTP.email == email, EmailOTP.consumed_at.is_(None))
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
        .where(EmailOTP.email == email, EmailOTP.consumed_at.is_(None))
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


@router.post("/login", response_model=AuthResponse, summary="Authenticate a user")
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    """Authenticate with an email or username and issue access and refresh tokens."""
    identifier = payload.email_or_username.strip().lower()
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
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_CREDENTIALS", "message": "Email or password is incorrect"},
        )

    now = datetime.now(timezone.utc)
    user.status = "online"
    user.last_seen = now
    await db.commit()
    await db.refresh(user)

    access = create_access_token(str(user.id))
    refresh = await create_refresh_token(db, str(user.id))
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "user": public_user(user, include_email=True),
    }


@router.post("/refresh", summary="Generate a new access token")
async def refresh(payload: RefreshRequest, db: AsyncSession = Depends(get_db)):
    record = await validate_refresh_token(db, payload.refresh_token)
    access = create_access_token(record.user_id)
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
    }


@router.post("/logout", summary="Revoke the refresh token")
async def logout(
    payload: LogoutRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await revoke_refresh_token(db, payload.refresh_token)
    user.status = "offline"
    user.last_seen = datetime.now(timezone.utc)
    await db.commit()
    return {"message": "Logged out successfully"}
