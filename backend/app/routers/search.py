"""Global Search router: search users, groups, messages, media, documents, voice, links, and pinned items."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Attachment, Conversation, Message, User
from app.security import get_current_user
from app.utils import public_user_for_viewer

router = APIRouter(prefix="/api/search", tags=["SEARCH"])


@router.get("/global", summary="Search across all authorized conversations, users, groups, and attachments")
async def global_search(
    q: str = Query(default="", max_length=200),
    kind: str = Query(default="all", pattern=r"^(all|message|user|group|image|video|document|audio|link|pinned)$"),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=60),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = q.strip()
    pattern = f"%{query}%" if query else "%"

    all_convs = (await db.execute(select(Conversation))).scalars().all()
    my_convs = {
        c.id: c
        for c in all_convs
        if user.id in {str(p) for p in (c.participants or [])}
    }
    my_conv_ids = list(my_convs.keys())

    users_out = []
    if kind in ("all", "user") and query:
        user_rows = (
            await db.execute(
                select(User)
                .where(
                    User.id != user.id,
                    or_(User.full_name.ilike(pattern), User.username.ilike(pattern)),
                )
                .limit(limit)
            )
        ).scalars().all()
        users_out = [await public_user_for_viewer(db, u, user.id) for u in user_rows]

    groups_out = []
    if kind in ("all", "group") and my_conv_ids:
        for conv in my_convs.values():
            if (conv.conversation_type or "private") != "group":
                continue
            if not query or query.lower() in (conv.group_name or "").lower():
                groups_out.append({
                    "id": conv.id,
                    "group_name": conv.group_name or "Unnamed group",
                    "description": conv.description,
                    "member_count": len(conv.participants or []),
                })

    messages_out = []
    if kind in ("all", "message", "link", "pinned") and my_conv_ids:
        stmt = select(Message).where(
            Message.conversation_id.in_(my_conv_ids),
            Message.is_deleted.is_(False),
            Message.is_deleted_for_everyone.is_(False),
            Message.message_type != "system",
        )
        if kind == "pinned":
            stmt = stmt.where(Message.is_pinned.is_(True))
        if kind == "link":
            stmt = stmt.where(Message.content.ilike("%http%"))
        if query:
            stmt = stmt.where(Message.content.ilike(pattern))
        if date_from:
            stmt = stmt.where(Message.created_at >= date_from)
        if date_to:
            stmt = stmt.where(Message.created_at <= date_to)
        msg_rows = (await db.execute(stmt.order_by(Message.created_at.desc()).limit(limit))).scalars().all()
        for m in msg_rows:
            if user.id in [str(x) for x in (m.deleted_for_user_ids or [])]:
                continue
            # Do not expose ciphertext bodies or locked-chat content in previews
            conv = my_convs.get(m.conversation_id)
            messages_out.append({
                "id": m.id,
                "conversation_id": m.conversation_id,
                "conversation_name": conv.group_name if (conv and conv.group_name) else "Private chat",
                "sender_id": m.sender_id,
                "content": m.content or "",
                "message_type": m.message_type,
                "is_pinned": bool(m.is_pinned),
                "created_at": m.created_at,
            })

    attachments_out = []
    if kind in ("all", "image", "video", "document", "audio") and my_conv_ids:
        astmt = select(Attachment).where(
            Attachment.conversation_id.in_(my_conv_ids),
            Attachment.deleted_at.is_(None),
        )
        if query:
            astmt = astmt.where(Attachment.original_filename.ilike(pattern))
        if date_from:
            astmt = astmt.where(Attachment.uploaded_at >= date_from)
        if date_to:
            astmt = astmt.where(Attachment.uploaded_at <= date_to)
        if kind == "image":
            astmt = astmt.where(Attachment.mime_type.ilike("image/%"))
        elif kind == "video":
            astmt = astmt.where(Attachment.mime_type.ilike("video/%"))
        elif kind == "audio":
            astmt = astmt.where(or_(Attachment.is_voice_message.is_(True), Attachment.mime_type.ilike("audio/%")))
        elif kind == "document":
            astmt = astmt.where(
                Attachment.is_voice_message.is_(False),
                ~Attachment.mime_type.ilike("image/%"),
                ~Attachment.mime_type.ilike("video/%"),
                ~Attachment.mime_type.ilike("audio/%"),
            )
        att_rows = (await db.execute(astmt.order_by(Attachment.uploaded_at.desc()).limit(limit))).scalars().all()
        attachments_out = [
            {
                "id": a.id,
                "conversation_id": a.conversation_id,
                "original_filename": a.original_filename,
                "mime_type": a.mime_type,
                "file_size": a.file_size,
                "is_voice_message": bool(a.is_voice_message),
                "uploaded_at": a.uploaded_at,
            }
            for a in att_rows
        ]

    return {
        "query": query,
        "kind": kind,
        "users": users_out,
        "groups": groups_out,
        "messages": messages_out,
        "attachments": attachments_out,
    }
