"""LAN-accessible Invite Users router with automatic SMTP email delivery,
secure unpredictable tokens, expiration validation, and retry support.
"""

import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.email_service import send_invite_email
from app.exceptions import EmailDeliveryError
from app.models import User, UserInvite
from app.security import get_current_user
from app.utils import parse_uuid

router = APIRouter(prefix="/api/invites", tags=["INVITES"])


class InviteCreate(BaseModel):
    email: EmailStr
    note: Optional[str] = Field(default=None, max_length=200)
    expires_hours: int = Field(default=72, ge=1, le=720)


def _invite_base_url(request: Request) -> str:
    configured = os.getenv("LAN_PUBLIC_URL", "").strip().rstrip("/")
    if configured:
        return configured
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    if host:
        return f"{proto}://{host}"
    return "https://localhost:5443"


def _format_expiry_label(hours: int) -> str:
    if hours >= 24 and hours % 24 == 0:
        days = hours // 24
        return "1 day" if days == 1 else f"{days} days"
    return "1 hour" if hours == 1 else f"{hours} hours"


def _serialize_invite(inv: UserInvite, base_url: str) -> dict:
    now = datetime.now(timezone.utc)
    exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=timezone.utc)
    effective_status = inv.status
    if effective_status == "pending" and exp <= now:
        effective_status = "expired"
    return {
        "id": inv.id,
        "code": inv.code,
        "invite_url": f"{base_url}/signup?invite={inv.code}",
        "email": inv.email,
        "note": inv.note,
        "status": effective_status,
        "email_sent": bool(inv.email_sent_at),
        "email_sent_at": inv.email_sent_at,
        "email_error": inv.email_error,
        "expires_at": inv.expires_at,
        "accepted_at": inv.accepted_at,
        "created_at": inv.created_at,
    }


@router.get("/", summary="List invitations created by the current user")
async def list_invites(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(UserInvite)
            .where(UserInvite.inviter_id == user.id)
            .order_by(UserInvite.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    base_url = _invite_base_url(request)
    return {"items": [_serialize_invite(r, base_url) for r in rows]}


@router.post("/", status_code=201, summary="Create a secure invitation and automatically send it via email")
async def create_invite(
    payload: InviteCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    recipient = str(payload.email).strip().lower()
    note = (payload.note or "").strip() or None
    code = f"LM-{secrets.token_urlsafe(12).replace('-', '').replace('_', '')[:12].upper()}"
    inv = UserInvite(
        inviter_id=user.id,
        code=code,
        email=recipient,
        note=note,
        status="pending",
        expires_at=now + timedelta(hours=payload.expires_hours),
        created_at=now,
    )
    db.add(inv)
    await db.commit()
    await db.refresh(inv)

    base_url = _invite_base_url(request)
    invite_url = f"{base_url}/signup?invite={inv.code}"
    expires_label = _format_expiry_label(payload.expires_hours)

    try:
        await send_invite_email(
            recipient=recipient,
            invite_url=invite_url,
            inviter_name=user.full_name or user.username,
            note=note,
            expires_label=expires_label,
        )
        inv.email_sent_at = datetime.now(timezone.utc)
        inv.email_error = None
    except EmailDeliveryError as exc:
        inv.email_error = exc.message[:290]
    await db.commit()
    await db.refresh(inv)
    return _serialize_invite(inv, base_url)


@router.post("/{invite_id}/resend", summary="Retry sending an existing pending invitation email without duplicates")
async def resend_invite(
    invite_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    iid = parse_uuid(invite_id, "invite_id")
    inv = (await db.execute(select(UserInvite).where(UserInvite.id == iid))).scalar_one_or_none()
    if not inv or inv.inviter_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "INVITE_NOT_FOUND", "message": "Invitation not found."})
    now = datetime.now(timezone.utc)
    exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=timezone.utc)
    if inv.status != "pending" or exp <= now:
        raise HTTPException(status_code=410, detail={"code": "INVITE_INVALID", "message": "This invitation is no longer active."})
    if not inv.email:
        raise HTTPException(status_code=400, detail={"code": "MISSING_EMAIL", "message": "No recipient email on this invitation."})

    base_url = _invite_base_url(request)
    invite_url = f"{base_url}/signup?invite={inv.code}"
    remaining_hours = max(1, int((exp - now).total_seconds() // 3600))
    try:
        await send_invite_email(
            recipient=inv.email,
            invite_url=invite_url,
            inviter_name=user.full_name or user.username,
            note=inv.note,
            expires_label=_format_expiry_label(remaining_hours),
        )
        inv.email_sent_at = datetime.now(timezone.utc)
        inv.email_error = None
    except EmailDeliveryError as exc:
        inv.email_error = exc.message[:290]
    await db.commit()
    await db.refresh(inv)
    return _serialize_invite(inv, base_url)


@router.get("/validate/{code}", summary="Validate an invitation code before registration")
async def validate_invite(
    code: str,
    email: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    cleaned = code.strip().upper()
    inv = (await db.execute(select(UserInvite).where(UserInvite.code == cleaned))).scalar_one_or_none()
    if not inv:
        raise HTTPException(status_code=404, detail={"code": "INVITE_NOT_FOUND", "message": "Invitation code not found."})
    now = datetime.now(timezone.utc)
    exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=timezone.utc)
    if inv.status != "pending" or exp <= now:
        raise HTTPException(status_code=410, detail={"code": "INVITE_INVALID", "message": "This invitation has expired or was already used."})
    if email and inv.email and email.strip().lower() != inv.email.lower():
        raise HTTPException(status_code=403, detail={"code": "INVITE_EMAIL_MISMATCH", "message": "This invitation is bound to a different email address."})
    return {"valid": True, "code": inv.code, "email": inv.email, "expires_at": inv.expires_at}


@router.delete("/{invite_id}", summary="Revoke a pending invitation")
async def revoke_invite(
    invite_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    iid = parse_uuid(invite_id, "invite_id")
    inv = (await db.execute(select(UserInvite).where(UserInvite.id == iid))).scalar_one_or_none()
    if not inv or inv.inviter_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "INVITE_NOT_FOUND", "message": "Invitation not found."})
    inv.status = "revoked"
    await db.commit()
    return {"revoked": True, "id": iid}
