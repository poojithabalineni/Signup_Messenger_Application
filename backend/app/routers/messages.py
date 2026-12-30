from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Attachment, Conversation, Message, SavedMessage, User
from app.routers.blocks import ensure_not_blocked_in_conversation
from app.routers.conversations import is_member
from app.schemas import ForwardMessageRequest, MessageCreate, MessageDeleteRequest, MessageReactionCreate, MessageUpdate
from app.security import get_current_user
from app.utils import parse_uuid
from app.websocket_manager import manager

router = APIRouter(prefix="/api/messages", tags=["MESSAGES"])


def is_deleted_for_everyone(message: Message) -> bool:
    return bool(message.is_deleted_for_everyone or message.is_deleted)


def message_response(message: Message) -> dict:
    deleted_for_everyone = is_deleted_for_everyone(message)
    delivered_to = list(message.delivered_to or [])
    read_by = list(message.read_by or [])
    sender_id = str(message.sender_id or "")
    status = (
        "read"
        if read_by
        else "delivered"
        if any(str(uid) != sender_id for uid in delivered_to)
        else "sent"
    )
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "sender_id": message.sender_id,
        "message_type": message.message_type,
        "client_message_id": message.client_message_id,
        "content": None if deleted_for_everyone else message.content,
        "attachment_id": None if deleted_for_everyone else message.attachment_id,
        "reply_to": message.reply_to,
        "read_by": [str(item) for item in read_by],
        "delivered_to": [str(item) for item in delivered_to],
        "is_edited": bool(message.is_edited),
        "is_deleted": deleted_for_everyone,
        "is_deleted_for_everyone": deleted_for_everyone,
        "deleted_at": message.deleted_at,
        "deleted_by": message.deleted_by,
        "created_at": message.created_at,
        "updated_at": message.updated_at,
        "delivery_status": status,
        "reactions": [
            {"user_id": str(reaction["user_id"]), "emoji": reaction["emoji"]}
            for reaction in ([] if deleted_for_everyone else (message.reactions or []))
        ],
        "read_timestamps": {str(uid): ts for uid, ts in (message.read_timestamps or {}).items()},
        "delivered_timestamps": {str(uid): ts for uid, ts in (message.delivered_timestamps or {}).items()},
        "is_pinned": bool(getattr(message, "is_pinned", False)),
        "pinned_at": getattr(message, "pinned_at", None),
        "pinned_by": getattr(message, "pinned_by", None),
        "expires_at": message.expires_at,
    }


async def detailed_message_response(db: AsyncSession, message: Message, viewer_id: Optional[str] = None) -> dict:
    response = message_response(message)
    deleted_for_everyone = is_deleted_for_everyone(message)

    sender = (
        (await db.execute(select(User).where(User.id == message.sender_id))).scalar_one_or_none()
        if message.sender_id
        else None
    )
    response["sender"] = (
        {
            "id": sender.id,
            "full_name": sender.full_name or sender.username or "Unavailable user",
            "username": sender.username or "",
            "profile_picture": sender.profile_picture,
        }
        if sender
        else None
    )

    attachment_id = None if deleted_for_everyone else message.attachment_id
    if attachment_id:
        attachment = (
            await db.execute(select(Attachment).where(Attachment.id == attachment_id))
        ).scalar_one_or_none()
        response["attachment"] = (
            {
                "id": attachment_id,
                "original_filename": attachment.original_filename,
                "file_size": attachment.file_size,
                "mime_type": attachment.mime_type,
                "is_voice_message": bool(attachment.is_voice_message),
                "duration_seconds": attachment.duration_seconds,
                "download_url": f"/api/attachments/{attachment_id}/download",
            }
            if attachment and not attachment.deleted_at
            else None
        )
    else:
        response["attachment"] = None

    if message.reply_to:
        parent = (
            await db.execute(select(Message).where(Message.id == message.reply_to))
        ).scalar_one_or_none()
        if parent and parent.conversation_id == response["conversation_id"]:
            parent_sender = (
                (await db.execute(select(User).where(User.id == parent.sender_id))).scalar_one_or_none()
                if parent.sender_id
                else None
            )
            parent_deleted = is_deleted_for_everyone(parent)
            parent_hidden_list = parent.deleted_for_user_ids or []
            parent_hidden_for_viewer = bool(parent_hidden_list) and (
                viewer_id is None or viewer_id in parent_hidden_list
            )
            response["reply_preview"] = {
                "id": parent.id,
                "content": (
                    "This message was deleted."
                    if parent_deleted
                    else "Reply target unavailable."
                    if parent_hidden_for_viewer
                    else parent.content
                ),
                "message_type": parent.message_type or "text",
                "sender_name": (
                    (parent_sender.full_name or parent_sender.username)
                    if parent_sender
                    else "Unavailable user"
                ),
            }
        else:
            response["reply_preview"] = None
    else:
        response["reply_preview"] = None

    if viewer_id:
        saved_row = (
            await db.execute(
                select(SavedMessage.id).where(
                    SavedMessage.user_id == viewer_id,
                    SavedMessage.message_id == message.id,
                ).limit(1)
            )
        ).scalar_one_or_none()
        response["is_saved"] = saved_row is not None
    else:
        response["is_saved"] = False

    return response


async def create_message(
    db: AsyncSession,
    conversation: Conversation,
    sender: User,
    content: Optional[str],
    message_type: str = "text",
    attachment_id: Optional[str] = None,
    reply_to: Optional[str] = None,
    client_message_id: Optional[str] = None,
) -> dict:
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    conversation_id = conversation.id
    sender_id = sender.id
    await ensure_not_blocked_in_conversation(db, conversation, sender_id)

    if reply_to:
        reply_uuid = parse_uuid(reply_to, "reply_to")
        parent = (
            await db.execute(
                select(Message).where(
                    Message.id == reply_uuid,
                    Message.conversation_id == conversation_id,
                    Message.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if not parent:
            raise HTTPException(
                status_code=404,
                detail={"code": "REPLY_NOT_FOUND", "message": "Reply target was not found in this conversation"},
            )

    connected = manager.connected_users(conversation_id)
    delivered_to = [sender_id]
    delivered_to.extend(
        str(participant)
        for participant in (conversation.participants or [])
        if str(participant) != sender_id and str(participant) in connected
    )

    expires_at = None
    if conversation.disappearing_duration_seconds and conversation.disappearing_duration_seconds > 0 and message_type != "system":
        expires_at = now + timedelta(seconds=conversation.disappearing_duration_seconds)

    msg = Message(
        conversation_id=conversation_id,
        sender_id=sender_id,
        message_type=message_type,
        content=content,
        attachment_id=attachment_id,
        reply_to=reply_to,
        client_message_id=client_message_id,
        read_by=[],
        delivered_to=delivered_to,
        is_edited=False,
        is_deleted=False,
        is_deleted_for_everyone=False,
        deleted_for_user_ids=[],
        reactions=[],
        read_timestamps={},
        delivered_timestamps={pid: now_iso for pid in delivered_to},
        expires_at=expires_at,
        created_at=now,
        updated_at=now,
    )
    db.add(msg)
    await db.flush()

    conversation.last_message_id = msg.id
    conversation.last_message_at = now
    conversation.updated_at = now
    await db.commit()
    await db.refresh(msg)

    response = await detailed_message_response(db, msg)
    await manager.broadcast(conversation_id, {"event": "message.received", "data": response})
    return response


@router.post("/", status_code=201, summary="Send a message")
async def send_message(
    payload: MessageCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, payload.conversation_id, user)
    if payload.message_type == "attachment":
        if not payload.attachment_id:
            raise HTTPException(
                status_code=422,
                detail={"code": "ATTACHMENT_REQUIRED", "message": "attachment_id is required"},
            )
        att_id = parse_uuid(payload.attachment_id, "attachment_id")
        attachment = (
            await db.execute(
                select(Attachment).where(
                    Attachment.id == att_id,
                    Attachment.conversation_id == conversation.id,
                )
            )
        ).scalar_one_or_none()
        if not attachment:
            raise HTTPException(
                status_code=404,
                detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found in this conversation"},
            )
    return await create_message(
        db,
        conversation,
        user,
        payload.content,
        payload.message_type,
        payload.attachment_id,
        payload.reply_to,
    )


@router.get("/saved/all", summary="List all saved/starred messages for the current user")
async def list_saved_messages(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(SavedMessage, Message)
            .join(Message, SavedMessage.message_id == Message.id)
            .where(
                SavedMessage.user_id == user.id,
                or_(Message.expires_at.is_(None), Message.expires_at > now),
            )
            .order_by(SavedMessage.created_at.desc())
        )
    ).all()
    items = []
    for saved, msg in rows:
        if msg.is_deleted_for_everyone or msg.is_deleted or user.id in [str(x) for x in (msg.deleted_for_user_ids or [])]:
            continue
        detail = await detailed_message_response(db, msg, user.id)
        detail["saved_at"] = saved.created_at
        items.append(detail)
    return {"items": items}


@router.get("/{conversation_id}", summary="Get message history")
async def message_history(
    conversation_id: str,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    before: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    date: Optional[str] = None,
):
    conversation = await is_member(db, conversation_id, user)
    now = datetime.now(timezone.utc)
    stmt = select(Message).where(
        Message.conversation_id == conversation.id,
        or_(Message.expires_at.is_(None), Message.expires_at > now),
    )
    if date:
        try:
            ist = ZoneInfo("Asia/Kolkata")
            day_start_ist = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=ist)
            day_end_ist = day_start_ist + timedelta(days=1)
            stmt = stmt.where(
                Message.created_at >= day_start_ist.astimezone(timezone.utc),
                Message.created_at < day_end_ist.astimezone(timezone.utc),
            )
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_DATE", "message": "date must be formatted as YYYY-MM-DD"},
            )
    if before:
        try:
            before_dt = datetime.fromisoformat(before.replace("Z", "+00:00"))
            stmt = stmt.where(Message.created_at < before_dt)
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_CURSOR", "message": "before must be an ISO timestamp"},
            )
    rows = (await db.execute(stmt.order_by(Message.created_at.desc()))).scalars().all()
    visible = [
        m
        for m in rows
        if m.is_deleted_for_everyone
        or m.is_deleted
        or user.id not in [str(x) for x in (m.deleted_for_user_ids or [])]
    ]
    sliced = visible[(page - 1) * limit : page * limit]
    items = [await detailed_message_response(db, item, user.id) for item in sliced]
    items.reverse()
    return {"items": items, "page": page, "limit": limit}


@router.put("/{message_id}", summary="Edit a message")
async def edit_message(
    message_id: str,
    payload: MessageUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    if message.sender_id != user.id:
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Only the original sender can edit this message"},
        )
    if message.message_type != "text" or is_deleted_for_everyone(message):
        raise HTTPException(
            status_code=400,
            detail={"code": "MESSAGE_NOT_EDITABLE", "message": "Only undeleted text messages can be edited"},
        )
    if user.id in (message.deleted_for_user_ids or []):
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})

    now = datetime.now(timezone.utc)
    message.content = payload.content
    message.is_edited = True
    message.updated_at = now
    await db.commit()
    await db.refresh(message)

    response = await detailed_message_response(db, message)
    await manager.broadcast(message.conversation_id, {"event": "message.edited", "data": response})
    return response


@router.delete("/{message_id}", summary="Delete a message for me or everyone")
async def delete_message(
    message_id: str,
    payload: MessageDeleteRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)

    deleted_for_everyone = is_deleted_for_everyone(message)
    if payload.delete_type == "for_everyone" and message.sender_id != user.id:
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Only the original sender can delete a message for everyone"},
        )
    if deleted_for_everyone:
        raise HTTPException(
            status_code=409,
            detail={"code": "MESSAGE_ALREADY_DELETED", "message": "Message was already deleted for everyone"},
        )

    conversation_id = message.conversation_id
    if payload.delete_type == "for_me":
        deleted_list = list(message.deleted_for_user_ids or [])
        if user.id in deleted_list:
            return {
                "message": "Message already deleted for you",
                "message_id": message_id,
                "delete_type": "for_me",
                "already_deleted": True,
            }
        message.deleted_for_user_ids = [*deleted_list, user.id]
        await db.commit()
        await manager.send_to_user(
            conversation_id,
            user.id,
            {"event": "message.deleted_for_me", "data": {"message_id": message_id, "user_id": user.id}},
        )
        return {
            "message": "Message deleted for you",
            "message_id": message_id,
            "delete_type": "for_me",
            "already_deleted": False,
        }

    now = datetime.now(timezone.utc)
    attachment_id = message.attachment_id
    message.is_deleted = True
    message.is_deleted_for_everyone = True
    message.content = None
    message.attachment_id = None
    message.reactions = []
    message.deleted_at = now
    message.deleted_by = user.id
    message.updated_at = now

    if attachment_id:
        att = (await db.execute(select(Attachment).where(Attachment.id == attachment_id))).scalar_one_or_none()
        if att:
            att.deleted_at = now
            att.deleted_by = user.id

    await db.commit()
    event_data = {
        "message_id": message_id,
        "delete_type": "for_everyone",
        "is_deleted_for_everyone": True,
        "deleted_at": now,
        "deleted_by": user.id,
    }
    await manager.broadcast(conversation_id, {"event": "message.deleted", "data": event_data})
    return {
        "message": "Message deleted for everyone",
        "message_id": message_id,
        **event_data,
        "already_deleted": False,
    }


@router.post("/{message_id}/read", summary="Mark a message as read")
async def read_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    if message.sender_id == user.id or is_deleted_for_everyone(message):
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_READ", "message": "This message cannot be marked as read"},
        )
    if user.id in (message.deleted_for_user_ids or []):
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})

    if not getattr(user, "read_receipts_enabled", True):
        return {
            "message": "Read receipts are disabled in your privacy settings",
            "message_id": message_id,
            "read": False,
            "newly_read": False,
            "read_at": None,
        }

    read_by = list(message.read_by or [])
    newly_read = user.id not in read_by
    read_at = datetime.now(timezone.utc)
    if newly_read:
        now_iso = read_at.isoformat()
        message.read_by = [*read_by, user.id]
        delivered_to = list(message.delivered_to or [])
        if user.id not in delivered_to:
            message.delivered_to = [*delivered_to, user.id]
        read_ts = dict(message.read_timestamps or {})
        read_ts[user.id] = now_iso
        message.read_timestamps = read_ts
        deliv_ts = dict(message.delivered_timestamps or {})
        deliv_ts[user.id] = now_iso
        message.delivered_timestamps = deliv_ts
        await db.commit()

        await manager.broadcast(
            message.conversation_id,
            {
                "event": "message.read",
                "data": {
                    "message_id": message_id,
                    "user_id": user.id,
                    "conversation_id": message.conversation_id,
                    "read_at": read_at,
                },
            },
        )
    return {
        "message": "Message marked as read",
        "message_id": message_id,
        "read": True,
        "newly_read": newly_read,
        "read_at": read_at if newly_read else (message.read_timestamps or {}).get(user.id),
    }


@router.put("/{message_id}/reactions", summary="Add or change my reaction to a message")
async def set_message_reaction(
    message_id: str,
    payload: MessageReactionCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    if is_deleted_for_everyone(message):
        raise HTTPException(
            status_code=400,
            detail={"code": "MESSAGE_DELETED", "message": "Deleted messages cannot be reacted to"},
        )
    if user.id in (message.deleted_for_user_ids or []):
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})

    filtered = [r for r in (message.reactions or []) if str(r.get("user_id")) != user.id]
    filtered.append({"user_id": user.id, "emoji": payload.emoji})
    message.reactions = filtered
    await db.commit()
    await db.refresh(message)

    reaction_data = {
        "message_id": message_id,
        "reactions": [{"user_id": str(r["user_id"]), "emoji": r["emoji"]} for r in (message.reactions or [])],
    }
    await manager.broadcast(message.conversation_id, {"event": "message.reaction", "data": reaction_data})
    return reaction_data


@router.get("/{conversation_id}/pinned", summary="List pinned messages in a conversation")
async def list_pinned_messages(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id == conversation.id,
                Message.is_pinned.is_(True),
                Message.is_deleted.is_(False),
                Message.is_deleted_for_everyone.is_(False),
                or_(Message.expires_at.is_(None), Message.expires_at > now),
            )
            .order_by(Message.pinned_at.desc(), Message.created_at.desc())
        )
    ).scalars().all()
    visible = [m for m in rows if user.id not in [str(x) for x in (m.deleted_for_user_ids or [])]]
    items = [await detailed_message_response(db, m, user.id) for m in visible]
    return {"items": items}


@router.post("/{message_id}/pin", summary="Pin a message in its conversation")
async def pin_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    if is_deleted_for_everyone(message) or user.id in (message.deleted_for_user_ids or []):
        raise HTTPException(status_code=400, detail={"code": "MESSAGE_DELETED", "message": "Deleted messages cannot be pinned"})
    now = datetime.now(timezone.utc)
    message.is_pinned = True
    message.pinned_at = now
    message.pinned_by = user.id
    await db.commit()
    await db.refresh(message)
    payload = await detailed_message_response(db, message, user.id)
    await manager.broadcast(message.conversation_id, {"event": "message.pinned", "data": payload})
    return payload


@router.delete("/{message_id}/pin", summary="Unpin a message in its conversation")
async def unpin_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    message.is_pinned = False
    message.pinned_at = None
    message.pinned_by = None
    await db.commit()
    await db.refresh(message)
    payload = await detailed_message_response(db, message, user.id)
    await manager.broadcast(message.conversation_id, {"event": "message.unpinned", "data": payload})
    return payload


@router.post("/{message_id}/save", status_code=201, summary="Star/save a message for later")
async def save_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    if is_deleted_for_everyone(message) or user.id in (message.deleted_for_user_ids or []):
        raise HTTPException(status_code=400, detail={"code": "MESSAGE_DELETED", "message": "Deleted messages cannot be saved"})
    existing = (
        await db.execute(
            select(SavedMessage).where(SavedMessage.user_id == user.id, SavedMessage.message_id == message.id)
        )
    ).scalar_one_or_none()
    if not existing:
        existing = SavedMessage(user_id=user.id, message_id=message.id, created_at=datetime.now(timezone.utc))
        db.add(existing)
        await db.commit()
    return {"message_id": message.id, "is_saved": True}


@router.delete("/{message_id}/save", summary="Remove a message from saved/starred messages")
async def unsave_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    await db.execute(
        delete(SavedMessage).where(SavedMessage.user_id == user.id, SavedMessage.message_id == msg_uuid)
    )
    await db.commit()
    return {"message_id": msg_uuid, "is_saved": False}


@router.post("/{message_id}/forward", status_code=201, summary="Forward a message to another conversation")
async def forward_message(
    message_id: str,
    payload: ForwardMessageRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    source_msg = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not source_msg:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, source_msg.conversation_id, user)
    if is_deleted_for_everyone(source_msg) or user.id in (source_msg.deleted_for_user_ids or []):
        raise HTTPException(status_code=400, detail={"code": "MESSAGE_DELETED", "message": "Deleted messages cannot be forwarded"})

    target_conv = await is_member(db, payload.target_conversation_id, user)
    return await create_message(
        db,
        target_conv,
        user,
        source_msg.content,
        message_type=source_msg.message_type if source_msg.message_type in ("text", "attachment", "voice") else "text",
        attachment_id=source_msg.attachment_id,
    )


@router.delete("/{message_id}/reactions", summary="Remove my reaction from a message")
async def remove_message_reaction(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)

    message.reactions = [r for r in (message.reactions or []) if str(r.get("user_id")) != user.id]
    await db.commit()
    await db.refresh(message)

    reaction_data = {
        "message_id": message_id,
        "reactions": [{"user_id": str(r["user_id"]), "emoji": r["emoji"]} for r in (message.reactions or [])],
    }
    await manager.broadcast(message.conversation_id, {"event": "message.reaction", "data": reaction_data})
    return reaction_data


@router.get("/{conversation_id}/pinned", summary="List pinned messages in a conversation")
async def list_pinned_messages(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id == conversation.id,
                Message.is_pinned.is_(True),
                Message.is_deleted.is_(False),
                Message.is_deleted_for_everyone.is_(False),
                or_(Message.expires_at.is_(None), Message.expires_at > now),
            )
            .order_by(Message.pinned_at.desc(), Message.created_at.desc())
        )
    ).scalars().all()
    visible = [m for m in rows if user.id not in [str(x) for x in (m.deleted_for_user_ids or [])]]
    items = [await detailed_message_response(db, m, user.id) for m in visible]
    return {"items": items}


@router.post("/{message_id}/pin", summary="Pin a message in its conversation")
async def pin_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    if is_deleted_for_everyone(message) or user.id in (message.deleted_for_user_ids or []):
        raise HTTPException(status_code=400, detail={"code": "MESSAGE_DELETED", "message": "Deleted messages cannot be pinned"})
    now = datetime.now(timezone.utc)
    message.is_pinned = True
    message.pinned_at = now
    message.pinned_by = user.id
    await db.commit()
    await db.refresh(message)
    payload = await detailed_message_response(db, message, user.id)
    await manager.broadcast(message.conversation_id, {"event": "message.pinned", "data": payload})
    return payload


@router.delete("/{message_id}/pin", summary="Unpin a message in its conversation")
async def unpin_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    message.is_pinned = False
    message.pinned_at = None
    message.pinned_by = None
    await db.commit()
    await db.refresh(message)
    payload = await detailed_message_response(db, message, user.id)
    await manager.broadcast(message.conversation_id, {"event": "message.unpinned", "data": payload})
    return payload


@router.post("/{message_id}/save", status_code=201, summary="Star/save a message for later")
async def save_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    message = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not message:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, message.conversation_id, user)
    if is_deleted_for_everyone(message) or user.id in (message.deleted_for_user_ids or []):
        raise HTTPException(status_code=400, detail={"code": "MESSAGE_DELETED", "message": "Deleted messages cannot be saved"})
    existing = (
        await db.execute(
            select(SavedMessage).where(SavedMessage.user_id == user.id, SavedMessage.message_id == message.id)
        )
    ).scalar_one_or_none()
    if not existing:
        existing = SavedMessage(user_id=user.id, message_id=message.id, created_at=datetime.now(timezone.utc))
        db.add(existing)
        await db.commit()
    return {"message_id": message.id, "is_saved": True}


@router.delete("/{message_id}/save", summary="Remove a message from saved/starred messages")
async def unsave_message(
    message_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    await db.execute(
        delete(SavedMessage).where(SavedMessage.user_id == user.id, SavedMessage.message_id == msg_uuid)
    )
    await db.commit()
    return {"message_id": msg_uuid, "is_saved": False}


@router.post("/{message_id}/forward", status_code=201, summary="Forward a message to another conversation")
async def forward_message(
    message_id: str,
    payload: ForwardMessageRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg_uuid = parse_uuid(message_id, "message_id")
    source_msg = (await db.execute(select(Message).where(Message.id == msg_uuid))).scalar_one_or_none()
    if not source_msg:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, source_msg.conversation_id, user)
    if is_deleted_for_everyone(source_msg) or user.id in (source_msg.deleted_for_user_ids or []):
        raise HTTPException(status_code=400, detail={"code": "MESSAGE_DELETED", "message": "Deleted messages cannot be forwarded"})

    target_conv = await is_member(db, payload.target_conversation_id, user)
    return await create_message(
        db,
        target_conv,
        user,
        source_msg.content,
        message_type=source_msg.message_type if source_msg.message_type in ("text", "attachment", "voice") else "text",
        attachment_id=source_msg.attachment_id,
    )
