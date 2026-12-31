"""Centralized security services for SEC-01, SEC-02, and SEC-03."""

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Optional

from fastapi import HTTPException
from jose import ExpiredSignatureError, JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Attachment, AttachmentAccess, Message, MessagePermission, SecurityActivity

logger = logging.getLogger(__name__)

DEFAULT_MESSAGE_POLICY = {
    "allow_forward": True,
    "allow_download": True,
    "allow_save": True,
}
SIGNED_ATTACHMENT_TTL_SECONDS = 300


async def record_security_activity(
    db: AsyncSession,
    user_id: str,
    event_type: str,
    description: str,
    ip_address: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
    commit: bool = False,
) -> None:
    """Persist a security audit event without logging sensitive message or file contents."""
    db.add(
        SecurityActivity(
            user_id=user_id,
            event_type=event_type,
            description=description[:300],
            ip_address=(ip_address or "")[:64] or None,
            metadata_json=metadata or {},
            created_at=datetime.now(timezone.utc),
        )
    )
    if commit:
        await db.commit()


async def get_message_permission_data(db: AsyncSession, message: Message) -> dict[str, Any]:
    """Return normalized permission policy and effective expiry for a message."""
    perm = (
        await db.execute(select(MessagePermission).where(MessagePermission.message_id == message.id))
    ).scalar_one_or_none()
    policy = {**DEFAULT_MESSAGE_POLICY, **(perm.policy_json or {})} if perm else dict(DEFAULT_MESSAGE_POLICY)
    expires_at = (perm.expires_at if perm and perm.expires_at else None) or message.expires_at
    return {
        "allow_forward": bool(policy.get("allow_forward", True)),
        "allow_download": bool(policy.get("allow_download", True)),
        "allow_save": bool(policy.get("allow_save", True)),
        "expires_at": expires_at,
        "updated_by": perm.updated_by if perm else None,
        "updated_at": perm.updated_at if perm else None,
    }


def is_message_expired(message: Message, perm_expires_at: Optional[datetime] = None) -> bool:
    """Check both message-level and permission-level expiration timestamps against UTC now."""
    now = datetime.now(timezone.utc)
    if message.expires_at and message.expires_at <= now:
        return True
    if perm_expires_at and perm_expires_at <= now:
        return True
    return False


async def enforce_message_action(
    db: AsyncSession,
    message: Message,
    actor_id: str,
    action: str,
) -> dict[str, Any]:
    """Validate that a message has not expired and permits the requested action ('forward', 'save', 'download')."""
    perm_data = await get_message_permission_data(db, message)
    if is_message_expired(message, perm_data.get("expires_at")):
        await record_security_activity(
            db,
            actor_id,
            f"message.{action}.denied_expired",
            f"Denied {action} on expired message",
            metadata={"message_id": message.id, "conversation_id": message.conversation_id},
            commit=True,
        )
        raise HTTPException(
            status_code=404,
            detail={"code": "MESSAGE_EXPIRED", "message": "This message has expired and is no longer accessible"},
        )

    flag_map = {
        "forward": "allow_forward",
        "save": "allow_save",
        "download": "allow_download",
    }
    flag = flag_map.get(action)
    if flag and not perm_data.get(flag, True):
        await record_security_activity(
            db,
            actor_id,
            f"message.{action}.denied",
            f"Denied {action} by sender permission policy",
            metadata={"message_id": message.id, "conversation_id": message.conversation_id},
            commit=True,
        )
        raise HTTPException(
            status_code=403,
            detail={"code": "ACTION_NOT_PERMITTED", "message": f"The sender disabled {action}ing for this message"},
        )
    return perm_data


async def get_attachment_access_record(db: AsyncSession, attachment_id: str) -> Optional[AttachmentAccess]:
    return (
        await db.execute(select(AttachmentAccess).where(AttachmentAccess.attachment_id == attachment_id))
    ).scalar_one_or_none()


async def ensure_attachment_accessible(
    db: AsyncSession,
    attachment: Attachment,
    actor_id: str,
) -> None:
    """Verify attachment is not revoked, not expired, and permitted by linked message policies."""
    access = await get_attachment_access_record(db, attachment.id)
    if access and access.revoked_at is not None:
        await record_security_activity(
            db,
            actor_id,
            "attachment.access.denied_revoked",
            "Attempted access to a revoked attachment",
            metadata={"attachment_id": attachment.id, "conversation_id": attachment.conversation_id},
            commit=True,
        )
        raise HTTPException(
            status_code=403,
            detail={"code": "ATTACHMENT_REVOKED", "message": "Access to this attachment has been revoked"},
        )

    linked_messages = (
        await db.execute(select(Message).where(Message.attachment_id == attachment.id))
    ).scalars().all()
    if linked_messages:
        # Check if all linked messages are expired or if any active linked message blocks download
        all_expired = True
        for msg in linked_messages:
            perm_data = await get_message_permission_data(db, msg)
            if not is_message_expired(msg, perm_data.get("expires_at")):
                all_expired = False
                if not perm_data.get("allow_download", True) and str(msg.sender_id) != str(actor_id):
                    raise HTTPException(
                        status_code=403,
                        detail={"code": "ACTION_NOT_PERMITTED", "message": "Downloading this attachment is disabled by the sender"},
                    )
        if all_expired:
            raise HTTPException(
                status_code=404,
                detail={"code": "ATTACHMENT_EXPIRED", "message": "This disappearing attachment has expired"},
            )


def create_signed_attachment_token(attachment_id: str, user_id: str, ttl_seconds: int = SIGNED_ATTACHMENT_TTL_SECONDS) -> tuple[str, datetime]:
    """Issue a short-lived signed token scoped to a single attachment and user."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=ttl_seconds)
    token = jwt.encode(
        {
            "sub": user_id,
            "att": attachment_id,
            "exp": expires_at,
            "iat": now,
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "type": "attachment_access",
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    return token, expires_at


def verify_signed_attachment_token(token: str, attachment_id: str) -> str:
    """Validate a short-lived attachment access token and return the authorized user_id."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
        )
        if payload.get("type") != "attachment_access" or payload.get("att") != attachment_id:
            raise JWTError("Token scope mismatch")
        user_id = payload.get("sub")
        if not user_id:
            raise JWTError("Missing subject")
        return str(user_id)
    except ExpiredSignatureError:
        raise HTTPException(
            status_code=401,
            detail={"code": "SIGNED_URL_EXPIRED", "message": "Attachment access link has expired"},
        )
    except JWTError:
        raise HTTPException(
            status_code=401,
            detail={"code": "INVALID_ACCESS_TOKEN", "message": "Attachment access link is invalid"},
        )
