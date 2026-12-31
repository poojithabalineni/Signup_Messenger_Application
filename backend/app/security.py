import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
import uuid
import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import ExpiredSignatureError, JWTError, jwt
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.database import get_db
from app.models import RefreshToken, User

bearer = HTTPBearer()
logger = logging.getLogger(__name__)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        logger.error("Malformed password hash encountered during verification")
        return False


def create_access_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.access_token_minutes)
    return jwt.encode(
        {
            "sub": user_id,
            "exp": expire,
            "iat": now,
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "type": "access",
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> str:
    """Decode and validate a JWT access token, returning the authenticated user_id."""
    payload = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
    )
    if payload.get("type") != "access":
        raise JWTError("Invalid token type")
    user_id = payload.get("sub")
    if not user_id:
        raise JWTError("Missing subject")
    return str(user_id)


async def create_refresh_token(
    db: AsyncSession,
    user_id: str,
    family_id: Optional[str] = None,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> str:
    now = datetime.now(timezone.utc)
    token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    expires_at = now + timedelta(days=settings.refresh_token_days)
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id or str(uuid.uuid4()),
            token_hash=token_hash,
            user_agent=(user_agent or "")[:255] or None,
            ip_address=(ip_address or "")[:64] or None,
            last_used_at=now,
            expires_at=expires_at,
            revoked_at=None,
        )
    )
    await db.commit()
    return token


async def rotate_refresh_token(
    db: AsyncSession,
    token: str,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> tuple[str, str, str]:
    """Validate and rotate a refresh token; revoke the entire token family if reuse is detected."""
    now = datetime.now(timezone.utc)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    record = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        )
    ).scalar_one_or_none()

    if not record:
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_REFRESH_TOKEN", "message": "Refresh token is invalid or expired"},
        )

    if record.revoked_at is not None:
        # Reuse of an already-rotated/revoked refresh token: revoke the entire token family
        logger.warning("Refresh token reuse detected for user %s family %s", record.user_id, record.family_id)
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == record.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await db.commit()
        raise HTTPException(
            status_code=401,
            detail={"code": "TOKEN_REUSE_DETECTED", "message": "Session invalidated due to token reuse. Please sign in again."},
        )

    if record.expires_at <= now:
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_REFRESH_TOKEN", "message": "Refresh token is invalid or expired"},
        )

    new_id = str(uuid.uuid4())
    new_token = secrets.token_urlsafe(48)
    new_hash = hashlib.sha256(new_token.encode()).hexdigest()

    record.revoked_at = now
    record.replaced_by_id = new_id
    record.last_used_at = now

    db.add(
        RefreshToken(
            id=new_id,
            user_id=record.user_id,
            family_id=record.family_id,
            token_hash=new_hash,
            user_agent=(user_agent or record.user_agent or "")[:255] or None,
            ip_address=(ip_address or record.ip_address or "")[:64] or None,
            last_used_at=now,
            expires_at=now + timedelta(days=settings.refresh_token_days),
            revoked_at=None,
        )
    )
    await db.commit()
    access = create_access_token(record.user_id)
    return access, new_token, record.user_id


async def revoke_refresh_token(db: AsyncSession, token: str) -> None:
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == token_hash, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()


async def revoke_all_user_refresh_tokens(db: AsyncSession, user_id: str) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )


async def validate_refresh_token(db: AsyncSession, token: str) -> RefreshToken:
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    result = await db.execute(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_REFRESH_TOKEN", "message": "Refresh token is invalid or expired"},
        )
    return record


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    token = credentials.credentials
    try:
        user_id = decode_access_token(token)
    except ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_EXPIRED", "message": "Access token has expired"},
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN", "message": "Access token is invalid or expired"},
        )
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "USER_NOT_FOUND", "message": "Authenticated user no longer exists"},
        )
    return user
