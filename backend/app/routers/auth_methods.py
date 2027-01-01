import base64
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.email_service import send_email, send_otp_email
from app.models import (
    AuthProviderIdentity,
    BackupRecoveryCode,
    EmailOTP,
    LoginHistory,
    PasskeyChallenge,
    PasskeyCredential,
    PasswordlessToken,
    PhoneCredential,
    PhoneOTP,
    TotpCredential,
    TrustedDevice,
    User,
)
from app.schemas import (
    EmailLoginVerifyRequest,
    MagicLinkSendRequest,
    MagicLinkVerifyRequest,
    PasskeyCompleteRequest,
    PasskeyLoginStartRequest,
    PasskeyRegisterStartRequest,
    PhoneSendRequest,
    PhoneVerifyRequest,
    TotpDisableRequest,
    TotpSetupVerifyRequest,
    TotpVerifyRequest,
)
from app.security import (
    create_access_token,
    create_refresh_token,
    get_current_user,
)
from app.utils import public_user

router = APIRouter(prefix="/api/auth", tags=["AUTHENTICATION"])
MAX_OTP_ATTEMPTS = 5


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _otp_hash(email: str, otp: str) -> str:
    return hashlib.sha256(f"{email.lower()}:{otp}".encode("utf-8")).hexdigest()


def _phone_e164(country_code: str, phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if not digits:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PHONE", "message": "Enter a valid mobile number."})
    country = "".join(ch for ch in country_code if ch.isdigit())
    combined = f"+{country}{digits}"
    if len(combined) < 8 or len(combined) > 16:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PHONE", "message": "Enter a valid mobile number."})
    return combined


def _set_refresh_cookie(response: Response, request: Request, refresh_token: str) -> None:
    response.set_cookie(
        key="lan_refresh_token",
        value=refresh_token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        samesite="lax",
        secure=(request.headers.get("x-forwarded-proto") or request.url.scheme) == "https",
        path="/api/auth",
    )


async def _issue_session(db: AsyncSession, request: Request, response: Response, user: User, provider: str) -> dict:
    now = datetime.now(timezone.utc)
    ip_address = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    user.status = "online"
    user.last_seen = now
    db.add(LoginHistory(
        user_id=user.id,
        provider=provider,
        outcome="success",
        ip_address=ip_address,
        user_agent=(user_agent or "")[:255] or None,
        suspicious=False,
    ))
    await db.commit()
    await db.refresh(user)
    access = create_access_token(str(user.id))
    refresh = await create_refresh_token(db, str(user.id), user_agent=user_agent, ip_address=ip_address)
    _set_refresh_cookie(response, request, refresh)
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "user": public_user(user, include_email=True),
    }


@router.post("/phone/send")
async def send_phone_otp(payload: PhoneSendRequest, request: Request, db: AsyncSession = Depends(get_db)):
    e164 = _phone_e164(payload.country_code, payload.phone)
    if not settings.twilio_account_sid or not settings.twilio_auth_token or not settings.twilio_verify_service_sid:
        raise HTTPException(status_code=503, detail={"code": "SMS_UNAVAILABLE", "message": "SMS delivery is not configured on this server."})
    now = datetime.now(timezone.utc)
    latest = (await db.execute(
        select(PhoneOTP).where(PhoneOTP.e164_phone == e164, PhoneOTP.consumed_at.is_(None)).order_by(PhoneOTP.created_at.desc()).limit(1)
    )).scalar_one_or_none()
    if latest and (now - latest.created_at).total_seconds() < settings.otp_resend_cooldown_seconds:
        remaining = int(settings.otp_resend_cooldown_seconds - (now - latest.created_at).total_seconds()) + 1
        raise HTTPException(status_code=429, headers={"Retry-After": str(remaining)}, detail={"code": "OTP_COOLDOWN", "message": f"Please wait {remaining} seconds."})

    try:
        from twilio.rest import Client
        await __import__("asyncio").to_thread(
            Client(settings.twilio_account_sid, settings.twilio_auth_token).verify.v2.services(
                settings.twilio_verify_service_sid
            ).verifications.create,
            to=e164,
            channel="sms",
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail={"code": "SMS_DELIVERY_FAILED", "message": "Unable to send SMS verification."}) from exc

    record = PhoneOTP(e164_phone=e164, expires_at=now + timedelta(minutes=settings.otp_expire_minutes), created_at=now)
    db.add(record)
    await db.commit()
    return {"message": "Verification code sent.", "phone": e164, "expires_in_seconds": settings.otp_expire_minutes * 60}


@router.post("/phone/verify")
async def verify_phone_otp(payload: PhoneVerifyRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    e164 = _phone_e164(payload.country_code, payload.phone)
    if not settings.twilio_account_sid or not settings.twilio_auth_token or not settings.twilio_verify_service_sid:
        raise HTTPException(status_code=503, detail={"code": "SMS_UNAVAILABLE", "message": "SMS verification is not configured."})

    now = datetime.now(timezone.utc)
    record = (await db.execute(
        select(PhoneOTP).where(PhoneOTP.e164_phone == e164, PhoneOTP.consumed_at.is_(None)).order_by(PhoneOTP.created_at.desc()).limit(1)
    )).scalar_one_or_none()
    if not record or record.expires_at <= now:
        raise HTTPException(status_code=400, detail={"code": "OTP_EXPIRED", "message": "The verification code expired. Request a new one."})
    if record.attempts >= MAX_OTP_ATTEMPTS:
        raise HTTPException(status_code=429, detail={"code": "OTP_MAX_ATTEMPTS", "message": "Too many invalid attempts."})

    try:
        from twilio.rest import Client
        verification = await __import__("asyncio").to_thread(
            Client(settings.twilio_account_sid, settings.twilio_auth_token).verify.v2.services(
                settings.twilio_verify_service_sid
            ).verification_checks.create,
            to=e164,
            code=payload.code,
        )
    except Exception as exc:
        record.attempts += 1
        await db.commit()
        raise HTTPException(status_code=400, detail={"code": "INVALID_PHONE_OTP", "message": "Invalid verification code."}) from exc
    if verification.status != "approved":
        record.attempts += 1
        await db.commit()
        raise HTTPException(status_code=400, detail={"code": "INVALID_PHONE_OTP", "message": "Invalid verification code."})

    record.verified_at = now
    credential = (await db.execute(select(PhoneCredential).where(PhoneCredential.e164_phone == e164, PhoneCredential.removed_at.is_(None)))).scalar_one_or_none()
    if not credential:
        await db.commit()
        raise HTTPException(status_code=404, detail={"code": "PHONE_NOT_LINKED", "message": "This phone number is not linked to an account."})
    user = await db.get(User, credential.user_id)
    if not user:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found."})
    record.consumed_at = now
    await db.commit()
    return await _issue_session(db, request, response, user, "phone")


@router.post("/phone/link")
async def link_phone(payload: PhoneVerifyRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    e164 = _phone_e164(payload.country_code, payload.phone)
    now = datetime.now(timezone.utc)
    record = (await db.execute(
        select(PhoneOTP).where(PhoneOTP.e164_phone == e164, PhoneOTP.verified_at.is_not(None), PhoneOTP.consumed_at.is_(None)).order_by(PhoneOTP.created_at.desc()).limit(1)
    )).scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=400, detail={"code": "PHONE_NOT_VERIFIED", "message": "Verify the phone number before linking it."})
    existing = (await db.execute(select(PhoneCredential).where(PhoneCredential.e164_phone == e164, PhoneCredential.removed_at.is_(None)))).scalar_one_or_none()
    if existing and existing.user_id != user.id:
        raise HTTPException(status_code=409, detail={"code": "PHONE_ALREADY_LINKED", "message": "This phone number is already linked to another account."})
    if not existing:
        db.add(PhoneCredential(user_id=user.id, e164_phone=e164, verified_at=now, created_at=now))
        user.phone_number = e164
    record.consumed_at = now
    await db.commit()
    return {"message": "Phone number linked.", "phone": e164}


@router.post("/email-otp/send")
async def send_email_login_otp(payload: MagicLinkSendRequest, request: Request, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()
    if not (await db.execute(select(User).where(User.email == email))).scalar_one_or_none():
        return {"message": "If an account exists for this email, a verification code has been sent.", "email": email}
    now = datetime.now(timezone.utc)
    latest = (await db.execute(
        select(EmailOTP).where(EmailOTP.email == email, EmailOTP.purpose == "email_login", EmailOTP.consumed_at.is_(None)).order_by(EmailOTP.created_at.desc()).limit(1)
    )).scalar_one_or_none()
    if latest and (now - latest.created_at).total_seconds() < settings.otp_resend_cooldown_seconds:
        remaining = int(settings.otp_resend_cooldown_seconds - (now - latest.created_at).total_seconds()) + 1
        raise HTTPException(status_code=429, detail={"code": "OTP_COOLDOWN", "message": f"Please wait {remaining} seconds."})
    otp = f"{secrets.randbelow(1000000):06d}"
    await send_otp_email(email, otp)
    db.add(EmailOTP(email=email, purpose="email_login", otp_hash=_otp_hash(email, otp), expires_at=now + timedelta(minutes=settings.otp_expire_minutes), created_at=now))
    await db.commit()
    return {"message": "If an account exists for this email, a verification code has been sent.", "email": email}


@router.post("/email-otp/verify")
async def verify_email_login_otp(payload: EmailLoginVerifyRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()
    now = datetime.now(timezone.utc)
    record = (await db.execute(
        select(EmailOTP).where(EmailOTP.email == email, EmailOTP.purpose == "email_login", EmailOTP.consumed_at.is_(None)).order_by(EmailOTP.created_at.desc()).limit(1)
    )).scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=400, detail={"code": "OTP_NOT_FOUND", "message": "No active verification code found."})
    if record.expires_at <= now:
        raise HTTPException(status_code=400, detail={"code": "OTP_EXPIRED", "message": "Verification code expired."})
    if record.attempts >= MAX_OTP_ATTEMPTS:
        raise HTTPException(status_code=429, detail={"code": "OTP_MAX_ATTEMPTS", "message": "Too many invalid attempts."})
    if record.otp_hash != _otp_hash(email, payload.code):
        record.attempts += 1
        await db.commit()
        raise HTTPException(status_code=400, detail={"code": "INVALID_OTP", "message": "Invalid verification code."})
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found."})
    record.consumed_at = now
    await db.commit()
    return await _issue_session(db, request, response, user, "email_otp")


@router.post("/magic-link/send")
async def send_magic_link(payload: MagicLinkSendRequest, db: AsyncSession = Depends(get_db)):
    email = str(payload.email).lower().strip()
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user:
        return {"message": "If an account exists for this email, a secure login link has been sent."}
    now = datetime.now(timezone.utc)
    token = secrets.token_urlsafe(32)
    db.add(PasswordlessToken(email=email, token_hash=_hash(token), expires_at=now + timedelta(minutes=15), created_at=now))
    await db.commit()
    base_url = settings.lan_public_url or (settings.cors_origins[0] if settings.cors_origins else "http://localhost:5173")
    link = f"{base_url.rstrip('/')}/login?magic_token={token}"
    await send_email(
        email,
        f"{settings.app_name} — Secure Login Link",
        f"Sign in with this link:\n{link}\n\nThis link expires in 15 minutes and can only be used once.",
        f'<p>Click <a href="{link}">this secure login link</a>. It expires in 15 minutes and is single-use.</p>',
    )
    return {"message": "If an account exists for this email, a secure login link has been sent."}


@router.post("/magic-link/verify")
async def verify_magic_link(payload: MagicLinkVerifyRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    token_hash = _hash(payload.token)
    record = (await db.execute(select(PasswordlessToken).where(PasswordlessToken.token_hash == token_hash))).scalar_one_or_none()
    if not record or record.consumed_at is not None or record.expires_at <= now:
        raise HTTPException(status_code=401, detail={"code": "INVALID_MAGIC_LINK", "message": "This login link is invalid or expired."})
    user = (await db.execute(select(User).where(User.email == record.email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found."})
    record.consumed_at = now
    await db.commit()
    return await _issue_session(db, request, response, user, "magic_link")


def _totp_fernet():
    try:
        from cryptography.fernet import Fernet
        key_material = getattr(settings, "totp_encryption_key", "") or settings.jwt_secret
        key = base64.urlsafe_b64encode(hashlib.sha256(key_material.encode()).digest())
        return Fernet(key)
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"code": "TOTP_UNAVAILABLE", "message": "TOTP encryption is not configured."}) from exc


@router.post("/totp/setup")
async def setup_totp(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    record = (await db.execute(select(TotpCredential).where(TotpCredential.user_id == user.id))).scalar_one_or_none()
    secret = pyotp.random_base32()
    fernet = _totp_fernet()
    encrypted = fernet.encrypt(secret.encode()).decode()
    if record:
        record.secret_encrypted = encrypted
        record.enabled = False
        record.enabled_at = None
    else:
        record = TotpCredential(user_id=user.id, secret_encrypted=encrypted)
        db.add(record)
    await db.commit()
    provisioning_uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=settings.totp_issuer)
    return {"secret": secret, "provisioning_uri": provisioning_uri}


@router.post("/totp/enable")
async def enable_totp(payload: TotpSetupVerifyRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    record = (await db.execute(select(TotpCredential).where(TotpCredential.user_id == user.id))).scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=400, detail={"code": "TOTP_NOT_SETUP", "message": "Set up an authenticator first."})
    secret = _totp_fernet().decrypt(record.secret_encrypted.encode()).decode()
    if not pyotp.TOTP(secret).verify(payload.code, valid_window=1):
        raise HTTPException(status_code=400, detail={"code": "INVALID_TOTP", "message": "Invalid authenticator code."})
    now = datetime.now(timezone.utc)
    record.enabled = True
    record.enabled_at = now
    backup_codes = sorted(secrets.token_hex(5).upper() for _ in range(10))
    for raw_code in backup_codes:
        db.add(BackupRecoveryCode(user_id=user.id, code_hash=hashlib.sha256(raw_code.encode()).hexdigest(), created_at=now))
    await db.commit()
    return {"message": "Two-factor authentication enabled.", "backup_codes": backup_codes}


@router.post("/totp/verify")
async def verify_totp(payload: TotpVerifyRequest, user: User = Depends(get_current_user)):
    raise HTTPException(status_code=501, detail={"code": "TOTP_CHALLENGE_NOT_CONFIGURED", "message": "TOTP login challenge integration is pending."})


@router.post("/totp/disable")
async def disable_totp(payload: TotpDisableRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    record = (await db.execute(select(TotpCredential).where(TotpCredential.user_id == user.id))).scalar_one_or_none()
    if not record or not record.enabled:
        raise HTTPException(status_code=400, detail={"code": "TOTP_NOT_ENABLED", "message": "Two-factor authentication is not enabled."})
    secret = _totp_fernet().decrypt(record.secret_encrypted.encode()).decode()
    if not pyotp.TOTP(secret).verify(payload.code, valid_window=1):
        raise HTTPException(status_code=400, detail={"code": "INVALID_TOTP", "message": "Invalid authenticator code."})
    record.enabled = False
    record.enabled_at = None
    await db.execute(update(BackupRecoveryCode).where(BackupRecoveryCode.user_id == user.id, BackupRecoveryCode.used_at.is_(None)).values(used_at=datetime.now(timezone.utc)))
    await db.commit()
    return {"message": "Two-factor authentication disabled."}


@router.post("/passkey/register/start")
async def passkey_register_start(
    payload: PasskeyRegisterStartRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not settings.webauthn_rp_id or not settings.webauthn_origin:
        raise HTTPException(status_code=503, detail={"code": "PASSKEY_UNAVAILABLE", "message": "WebAuthn is not configured on this server."})
    try:
        from webauthn import generate_registration_options
        challenge_bytes = secrets.token_bytes(32)
        challenge = base64.urlsafe_b64encode(challenge_bytes).rstrip(b"=").decode()
        options = generate_registration_options(
            rp_id=settings.webauthn_rp_id,
            rp_name=settings.webauthn_rp_name,
            user_id=user.id.encode(),
            user_name=user.email,
            user_display_name=user.full_name,
            challenge=challenge_bytes,
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"code": "PASSKEY_UNAVAILABLE", "message": "Passkey support is unavailable."}) from exc

    now = datetime.now(timezone.utc)
    db.add(PasskeyChallenge(
        user_id=user.id,
        challenge_hash=challenge,
        mode="registration",
        rp_id=settings.webauthn_rp_id,
        origin=settings.webauthn_origin,
        expires_at=now + timedelta(minutes=5),
        created_at=now,
    ))
    await db.commit()
    return {
        "challenge_id": (await db.execute(select(PasskeyChallenge).where(PasskeyChallenge.challenge_hash == challenge))).scalar_one().id,
        "options": options if isinstance(options, dict) else json.loads(options.model_dump_json()) if hasattr(options, "model_dump_json") else vars(options),
    }


@router.post("/passkey/register/finish")
async def passkey_register_finish(
    payload: PasskeyCompleteRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    challenge = (await db.execute(select(PasskeyChallenge).where(PasskeyChallenge.id == payload.challenge_id))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not challenge or challenge.user_id != user.id or challenge.mode != "registration" or challenge.consumed_at or challenge.expires_at <= now:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PASSKEY_CHALLENGE", "message": "Passkey registration challenge is invalid or expired."})
    try:
        from webauthn import verify_registration_response
        from webauthn.helpers import parse_registration_credential_json
        credential = parse_registration_credential_json(json.dumps(payload.credential))
        result = verify_registration_response(
            credential=credential,
            expected_challenge=base64.urlsafe_b64decode(challenge.challenge_hash),
            expected_rp_id=challenge.rp_id,
            expected_origin=challenge.origin,
            require_user_verification=True,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PASSKEY", "message": "Passkey verification failed."}) from exc

    credential_id = base64.urlsafe_b64encode(result.credential_id).rstrip(b"=").decode()
    public_key = base64.urlsafe_b64encode(result.credential_public_key).decode()
    db.add(PasskeyCredential(
        user_id=user.id,
        credential_id=credential_id,
        public_key=public_key,
        sign_count=result.sign_count,
        transports=payload.credential.get("response", {}).get("transports", []),
        created_at=now,
    ))
    challenge.consumed_at = now
    await db.commit()
    return {"message": "Passkey registered."}


@router.post("/passkey/login/start")
async def passkey_login_start(payload: PasskeyLoginStartRequest, db: AsyncSession = Depends(get_db)):
    if not settings.webauthn_rp_id or not settings.webauthn_origin:
        raise HTTPException(status_code=503, detail={"code": "PASSKEY_UNAVAILABLE", "message": "WebAuthn is not configured."})
    user = None
    if payload.email_or_username:
        identifier = payload.email_or_username.strip().lower()
        user = (await db.execute(select(User).where((User.email == identifier) | (User.username == identifier)))).scalar_one_or_none()
    try:
        from webauthn import generate_authentication_options
        challenge_bytes = secrets.token_bytes(32)
        challenge = base64.urlsafe_b64encode(challenge_bytes).rstrip(b"=").decode()
        options = generate_authentication_options(rp_id=settings.webauthn_rp_id, challenge=challenge_bytes)
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"code": "PASSKEY_UNAVAILABLE", "message": "Passkey support is unavailable."}) from exc
    now = datetime.now(timezone.utc)
    db.add(PasskeyChallenge(
        user_id=user.id if user else None,
        challenge_hash=challenge,
        mode="authentication",
        rp_id=settings.webauthn_rp_id,
        origin=settings.webauthn_origin,
        expires_at=now + timedelta(minutes=5),
        created_at=now,
    ))
    await db.commit()
    challenge_row = (await db.execute(select(PasskeyChallenge).where(PasskeyChallenge.challenge_hash == challenge))).scalar_one()
    return {
        "challenge_id": challenge_row.id,
        "options": options if isinstance(options, dict) else json.loads(options.model_dump_json()) if hasattr(options, "model_dump_json") else vars(options),
    }


@router.post("/passkey/login/finish")
async def passkey_login_finish(payload: PasskeyCompleteRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc)
    challenge = (await db.execute(select(PasskeyChallenge).where(PasskeyChallenge.id == payload.challenge_id))).scalar_one_or_none()
    if not challenge or challenge.mode != "authentication" or challenge.consumed_at or challenge.expires_at <= now:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PASSKEY_CHALLENGE", "message": "Passkey challenge is invalid or expired."})
    credential_id = payload.credential.get("id")
    credential = (await db.execute(
        select(PasskeyCredential).where(
            PasskeyCredential.credential_id == credential_id,
            PasskeyCredential.removed_at.is_(None),
        )
    )).scalar_one_or_none()
    if not credential:
        raise HTTPException(status_code=401, detail={"code": "UNKNOWN_PASSKEY", "message": "Passkey is not registered."})
    try:
        from webauthn import verify_authentication_response
        from webauthn.helpers import parse_authentication_credential_json
        parsed = parse_authentication_credential_json(json.dumps(payload.credential))
        result = verify_authentication_response(
            credential=parsed,
            expected_challenge=base64.urlsafe_b64decode(challenge.challenge_hash),
            expected_rp_id=challenge.rp_id,
            expected_origin=challenge.origin,
            credential_public_key=base64.urlsafe_b64decode(credential.public_key),
            credential_current_sign_count=credential.sign_count,
            require_user_verification=True,
        )
    except Exception as exc:
        raise HTTPException(status_code=401, detail={"code": "INVALID_PASSKEY", "message": "Passkey authentication failed."}) from exc
    credential.sign_count = result.new_sign_count
    credential.last_used_at = now
    challenge.consumed_at = now
    await db.commit()
    user = await db.get(User, credential.user_id)
    if not user:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Account not found."})
    return await _issue_session(db, request, response, user, "passkey")


@router.get("/providers")
async def list_providers(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AuthProviderIdentity).where(AuthProviderIdentity.user_id == user.id, AuthProviderIdentity.removed_at.is_(None)))).scalars().all()
    phones = (await db.execute(select(PhoneCredential).where(PhoneCredential.user_id == user.id, PhoneCredential.removed_at.is_(None)))).scalars().all()
    passkeys = (await db.execute(select(PasskeyCredential).where(PasskeyCredential.user_id == user.id, PasskeyCredential.removed_at.is_(None)))).scalars().all()
    return {
        "providers": [{"provider": row.provider, "email": row.email, "verified": row.verified, "linked_at": row.linked_at} for row in rows],
        "phone_numbers": [row.e164_phone for row in phones],
        "passkeys": [{"id": row.id, "name": row.name, "last_used_at": row.last_used_at, "created_at": row.created_at} for row in passkeys],
    }


@router.delete("/providers/{provider}")
async def remove_provider(provider: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    row = (await db.execute(select(AuthProviderIdentity).where(AuthProviderIdentity.user_id == user.id, AuthProviderIdentity.provider == provider, AuthProviderIdentity.removed_at.is_(None)))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "PROVIDER_NOT_LINKED", "message": "This login provider is not linked."})
    usable = (await db.execute(select(AuthProviderIdentity).where(AuthProviderIdentity.user_id == user.id, AuthProviderIdentity.removed_at.is_(None), AuthProviderIdentity.provider != provider))).scalars().first()
    if not usable and not user.password_hash:
        raise HTTPException(status_code=400, detail={"code": "RECOVERY_METHOD_REQUIRED", "message": "Keep at least one usable login method."})
    row.removed_at = datetime.now(timezone.utc)
    await db.commit()
    return {"message": "Provider disconnected."}


@router.delete("/passkeys/{passkey_id}")
async def remove_passkey(passkey_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    row = (await db.execute(select(PasskeyCredential).where(PasskeyCredential.id == passkey_id, PasskeyCredential.user_id == user.id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "PASSKEY_NOT_FOUND", "message": "Passkey not found."})
    row.removed_at = datetime.now(timezone.utc)
    await db.commit()
    return {"message": "Passkey removed."}


@router.get("/login-history")
async def login_history(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(LoginHistory).where(LoginHistory.user_id == user.id).order_by(LoginHistory.created_at.desc()).limit(100))).scalars().all()
    return {"items": [
        {"provider": row.provider, "outcome": row.outcome, "ip_address": row.ip_address, "user_agent": row.user_agent, "suspicious": row.suspicious, "reason": row.reason, "created_at": row.created_at}
        for row in rows
    ]}
