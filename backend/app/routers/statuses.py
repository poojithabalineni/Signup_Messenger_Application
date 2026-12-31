"""WhatsApp-style Status router: 24-hour expiring text, photo, and video statuses
with view tracking, reactions, replies (routed to DM conversation), and secure media serving.
"""

import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import Conversation, Message, StatusUpdate, User
from app.security import get_current_user
from app.utils import parse_uuid, public_user_for_viewer

router = APIRouter(prefix="/api/statuses", tags=["STATUSES"])

STATUS_MEDIA_DIR = settings.upload_dir / "statuses"
STATUS_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_STATUS_MIME = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
}
MAX_STATUS_MEDIA_BYTES = 50 * 1024 * 1024  # 50 MB


class StatusCreate(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    bg_color: str = Field(default="#005c4b", max_length=24)


class StatusReaction(BaseModel):
    emoji: str = Field(min_length=1, max_length=8)


class StatusReply(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def _serialize_status(row: StatusUpdate, author_dict: Optional[dict], viewer_id: str) -> dict:
    viewers = list(row.viewers or [])
    is_viewed = any(v.get("user_id") == viewer_id for v in viewers)
    media_url = f"/api/statuses/{row.id}/media" if row.media_filename else None
    data = {
        "id": row.id,
        "user_id": row.user_id,
        "author": author_dict,
        "content": row.content,
        "bg_color": row.bg_color,
        "media_url": media_url,
        "media_mime_type": row.media_mime_type,
        "media_type": (
            "video"
            if (row.media_mime_type or "").startswith("video/")
            else "image"
            if (row.media_mime_type or "").startswith("image/")
            else "text"
        ),
        "reactions": list(row.reactions or []),
        "is_viewed": is_viewed or row.user_id == viewer_id,
        "view_count": len(viewers),
        "expires_at": row.expires_at,
        "created_at": row.created_at,
    }
    if row.user_id == viewer_id:
        data["viewers"] = viewers
    return data


@router.get("/", summary="List active (non-expired) status updates")
async def list_statuses(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(StatusUpdate)
            .where(StatusUpdate.expires_at > now)
            .order_by(StatusUpdate.created_at.desc())
            .limit(150)
        )
    ).scalars().all()
    items = []
    for row in rows:
        author = (await db.execute(select(User).where(User.id == row.user_id))).scalar_one_or_none()
        author_dict = await public_user_for_viewer(db, author, user.id) if author else None
        items.append(_serialize_status(row, author_dict, user.id))
    return {"items": items}


@router.post("/", status_code=201, summary="Post a new 24-hour text status update")
async def create_status(
    payload: StatusCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    row = StatusUpdate(
        user_id=user.id,
        content=payload.content.strip(),
        bg_color=payload.bg_color.strip() or "#005c4b",
        reactions=[],
        viewers=[],
        expires_at=now + timedelta(hours=24),
        created_at=now,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    author_dict = await public_user_for_viewer(db, user, user.id)
    return _serialize_status(row, author_dict, user.id)


@router.post("/upload", status_code=201, summary="Upload a photo or video 24-hour status update")
async def upload_status_media(
    file: UploadFile = File(...),
    caption: str = Form(default=""),
    bg_color: str = Form(default="#0b141a"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    mime = (file.content_type or "").lower().strip()
    if mime not in ALLOWED_STATUS_MIME:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "UNSUPPORTED_STATUS_MEDIA",
                "message": "Only JPG, PNG, WEBP, GIF images and MP4, WEBM, MOV videos are supported.",
            },
        )
    ext = ALLOWED_STATUS_MIME[mime]
    safe_name = f"st_{secrets.token_hex(12)}{ext}"
    STATUS_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    dest = STATUS_MEDIA_DIR / safe_name

    size = 0
    try:
        with dest.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_STATUS_MEDIA_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail={"code": "STATUS_MEDIA_TOO_LARGE", "message": "Status media must be 50 MB or smaller."},
                    )
                out.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    except OSError:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail={"code": "UPLOAD_FAILED", "message": "Could not save status media."})

    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail={"code": "EMPTY_FILE", "message": "Uploaded file is empty."})

    now = datetime.now(timezone.utc)
    row = StatusUpdate(
        user_id=user.id,
        content=(caption or "").strip()[:500],
        bg_color=bg_color.strip() or "#0b141a",
        media_filename=safe_name,
        media_mime_type=mime,
        reactions=[],
        viewers=[],
        expires_at=now + timedelta(hours=24),
        created_at=now,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    author_dict = await public_user_for_viewer(db, user, user.id)
    return _serialize_status(row, author_dict, user.id)


@router.get("/{status_id}/media", summary="Serve active status media file securely")
async def get_status_media(
    status_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = parse_uuid(status_id, "status_id")
    now = datetime.now(timezone.utc)
    row = (await db.execute(select(StatusUpdate).where(StatusUpdate.id == sid))).scalar_one_or_none()
    if not row or not row.media_filename:
        raise HTTPException(status_code=404, detail={"code": "STATUS_MEDIA_NOT_FOUND", "message": "Status media not found."})
    exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if exp <= now:
        raise HTTPException(status_code=410, detail={"code": "STATUS_EXPIRED", "message": "This status has expired."})
    path = (STATUS_MEDIA_DIR / Path(row.media_filename).name).resolve()
    if not path.exists():
        raise HTTPException(status_code=404, detail={"code": "STATUS_MEDIA_NOT_FOUND", "message": "Media file missing."})
    return FileResponse(path, media_type=row.media_mime_type or "application/octet-stream")


@router.post("/{status_id}/view", summary="Record that the current user viewed a status update")
async def mark_status_viewed(
    status_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = parse_uuid(status_id, "status_id")
    row = (await db.execute(select(StatusUpdate).where(StatusUpdate.id == sid))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "STATUS_NOT_FOUND", "message": "Status not found"})
    if row.user_id != user.id:
        viewers = list(row.viewers or [])
        if not any(v.get("user_id") == user.id for v in viewers):
            viewers.append({
                "user_id": user.id,
                "name": user.full_name,
                "username": user.username,
                "viewed_at": datetime.now(timezone.utc).isoformat(),
            })
            row.viewers = viewers
            await db.commit()
    return {"id": row.id, "viewed": True, "view_count": len(row.viewers or [])}


@router.post("/{status_id}/reply", summary="Reply to a status update via direct message")
async def reply_status(
    status_id: str,
    payload: StatusReply,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = parse_uuid(status_id, "status_id")
    row = (await db.execute(select(StatusUpdate).where(StatusUpdate.id == sid))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "STATUS_NOT_FOUND", "message": "Status not found"})
    if row.user_id == user.id:
        raise HTTPException(status_code=400, detail={"code": "CANNOT_REPLY_SELF", "message": "You cannot reply to your own status."})

    # Find or create direct conversation between viewer and status owner
    pair = sorted([user.id, row.user_id])
    convs = (
        await db.execute(select(Conversation).where(Conversation.conversation_type == "direct"))
    ).scalars().all()
    target = next((c for c in convs if sorted(c.participants or []) == pair), None)
    now = datetime.now(timezone.utc)
    if not target:
        target = Conversation(
            conversation_type="direct",
            participants=pair,
            created_at=now,
            updated_at=now,
            last_message_at=now,
        )
        db.add(target)
        await db.flush()

    snippet = row.content[:60] if row.content else ("Photo status" if (row.media_mime_type or "").startswith("image/") else "Video status")
    msg = Message(
        conversation_id=target.id,
        sender_id=user.id,
        message_type="text",
        content=f"Replied to status ({snippet}): {payload.text.strip()}",
        delivered_to=[user.id],
        read_by=[],
        created_at=now,
        updated_at=now,
    )
    db.add(msg)
    target.last_message_at = now
    await db.commit()
    return {"sent": True, "conversation_id": target.id, "message_id": msg.id}


@router.post("/{status_id}/react", summary="React to an active status update")
async def react_status(
    status_id: str,
    payload: StatusReaction,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = parse_uuid(status_id, "status_id")
    row = (await db.execute(select(StatusUpdate).where(StatusUpdate.id == sid))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "STATUS_NOT_FOUND", "message": "Status not found"})
    existing = [r for r in (row.reactions or []) if r.get("user_id") != user.id]
    existing.append({"user_id": user.id, "emoji": payload.emoji})
    row.reactions = existing
    await db.commit()
    return {"id": row.id, "reactions": row.reactions}


@router.delete("/{status_id}", summary="Delete your own status update")
async def delete_status(
    status_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = parse_uuid(status_id, "status_id")
    row = (await db.execute(select(StatusUpdate).where(StatusUpdate.id == sid))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "STATUS_NOT_FOUND", "message": "Status not found"})
    if row.user_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "You can only delete your own status."})
    if row.media_filename:
        (STATUS_MEDIA_DIR / Path(row.media_filename).name).unlink(missing_ok=True)
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "id": sid}
