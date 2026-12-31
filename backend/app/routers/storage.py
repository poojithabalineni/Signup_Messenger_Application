"""Real PostgreSQL-backed Storage Manager and Media/Links/Documents endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Attachment, Conversation, Message, User
from app.routers.conversations import is_member
from app.security import get_current_user

router = APIRouter(prefix="/api", tags=["STORAGE"])


def _category_of(mime: str | None) -> str:
    m = (mime or "").lower()
    if m.startswith("image/"):
        return "images"
    if m.startswith("video/"):
        return "videos"
    if m.startswith("audio/"):
        return "audio"
    return "documents"


@router.get("/storage/summary", summary="Get real storage usage across user's conversations")
async def get_storage_summary(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    all_convs = (await db.execute(select(Conversation))).scalars().all()
    my_convs = {
        c.id: c
        for c in all_convs
        if user.id in {str(p) for p in (c.participants or [])}
    }
    if not my_convs:
        return {
            "total_bytes": 0,
            "categories": {"images": 0, "videos": 0, "documents": 0, "audio": 0},
            "conversations": [],
        }

    atts = (
        await db.execute(
            select(Attachment).where(
                Attachment.conversation_id.in_(list(my_convs.keys())),
                Attachment.deleted_at.is_(None),
            )
        )
    ).scalars().all()

    categories = {"images": 0, "videos": 0, "documents": 0, "audio": 0}
    per_conv: dict[str, dict] = {}
    total_bytes = 0

    for att in atts:
        size = int(att.file_size or 0)
        cat = "audio" if att.is_voice_message else _category_of(att.mime_type)
        categories[cat] += size
        total_bytes += size

        entry = per_conv.setdefault(
            att.conversation_id,
            {
                "conversation_id": att.conversation_id,
                "name": my_convs[att.conversation_id].group_name or "Private chat",
                "total_bytes": 0,
                "file_count": 0,
            },
        )
        entry["total_bytes"] += size
        entry["file_count"] += 1

    conv_list = sorted(per_conv.values(), key=lambda x: x["total_bytes"], reverse=True)
    return {
        "total_bytes": total_bytes,
        "categories": categories,
        "conversations": conv_list,
    }


@router.get("/conversations/{conversation_id}/media-summary", summary="Paginated Media, Links, and Documents for a conversation")
async def get_conversation_media_summary(
    conversation_id: str,
    kind: str = Query(default="media", pattern=r"^(media|documents|links)$"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    offset = (page - 1) * limit

    if kind == "links":
        msgs = (
            await db.execute(
                select(Message)
                .where(
                    Message.conversation_id == conv.id,
                    Message.is_deleted.is_(False),
                    Message.is_deleted_for_everyone.is_(False),
                    Message.content.ilike("%http%"),
                )
                .order_by(Message.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
        ).scalars().all()
        items = [
            {
                "message_id": m.id,
                "content": m.content,
                "created_at": m.created_at,
                "sender_id": m.sender_id,
            }
            for m in msgs
        ]
        return {"kind": "links", "page": page, "limit": limit, "items": items}

    atts = (
        await db.execute(
            select(Attachment)
            .where(
                Attachment.conversation_id == conv.id,
                Attachment.deleted_at.is_(None),
            )
            .order_by(Attachment.uploaded_at.desc())
        )
    ).scalars().all()

    filtered = []
    for att in atts:
        cat = "audio" if att.is_voice_message else _category_of(att.mime_type)
        if kind == "media" and cat in ("images", "videos"):
            filtered.append(att)
        elif kind == "documents" and cat in ("documents", "audio"):
            filtered.append(att)

    sliced = filtered[offset : offset + limit]
    return {
        "kind": kind,
        "page": page,
        "limit": limit,
        "total": len(filtered),
        "items": [
            {
                "id": a.id,
                "original_filename": a.original_filename,
                "mime_type": a.mime_type,
                "file_size": a.file_size,
                "is_voice_message": bool(a.is_voice_message),
                "uploaded_at": a.uploaded_at,
                "download_url": f"/api/attachments/{a.id}/download",
            }
            for a in sliced
        ],
    }
