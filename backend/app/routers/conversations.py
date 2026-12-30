from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Attachment, Conversation, ConversationPreference, Message, User
from app.routers.blocks import get_block_status
from app.schemas import ConversationCreate, ConversationPreferenceUpdate, DisappearingMessagesUpdate
from app.security import get_current_user
from app.utils import parse_uuid, public_user_for_viewer
from app.websocket_manager import manager

router = APIRouter(prefix="/api/conversations", tags=["CONVERSATIONS"])


async def is_member(db: AsyncSession, conversation_id: str, user: User) -> Conversation:
    conv_id = parse_uuid(conversation_id, "conversation_id")
    conversation = (await db.execute(select(Conversation).where(Conversation.id == conv_id))).scalar_one_or_none()
    participants = conversation.participants if conversation else []
    if not conversation or user.id not in {str(item) for item in participants}:
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "You are not a participant in this conversation"},
        )
    return conversation


async def conversation_response(db: AsyncSession, conversation: Conversation, current_user_id: str) -> dict:
    participant_ids = [str(item) for item in (conversation.participants or [])]
    participants = []
    if participant_ids:
        users = (await db.execute(select(User).where(User.id.in_(participant_ids)))).scalars().all()
        participants = [await public_user_for_viewer(db, item, current_user_id) for item in users]
    participants_by_id = {participant["id"]: participant for participant in participants}
    conversation_type = conversation.conversation_type or "private"
    other_participant = next(
        (
            participants_by_id.get(pid)
            for pid in participant_ids
            if pid != current_user_id and participants_by_id.get(pid)
        ),
        None,
    )

    msg_rows = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at.desc())
        )
    ).scalars().all()

    now = datetime.now(timezone.utc)
    latest = None
    unread_count = 0
    for msg in msg_rows:
        if msg.expires_at and msg.expires_at <= now:
            continue
        deleted_for_everyone = bool(msg.is_deleted_for_everyone or msg.is_deleted)
        deleted_for_me = current_user_id in [str(x) for x in (msg.deleted_for_user_ids or [])]
        if latest is None and (deleted_for_everyone or not deleted_for_me):
            latest = msg
        if (
            msg.sender_id != current_user_id
            and not deleted_for_everyone
            and not deleted_for_me
            and current_user_id not in [str(x) for x in (msg.read_by or [])]
        ):
            unread_count += 1

    latest_message = None
    if latest:
        deleted_for_everyone = bool(latest.is_deleted_for_everyone or latest.is_deleted)
        latest_message = {
            "id": latest.id,
            "content": "This message was deleted." if deleted_for_everyone else latest.content,
            "message_type": "text" if deleted_for_everyone else latest.message_type,
            "attachment_id": None if deleted_for_everyone else latest.attachment_id,
            "created_at": latest.created_at,
            "sender_id": latest.sender_id,
        }
        if latest.attachment_id and not deleted_for_everyone:
            att = (
                await db.execute(select(Attachment).where(Attachment.id == latest.attachment_id))
            ).scalar_one_or_none()
            latest_message["attachment"] = (
                {
                    "id": att.id,
                    "original_filename": att.original_filename,
                    "mime_type": att.mime_type,
                    "file_size": att.file_size,
                }
                if att
                else None
            )

    is_blocked_by_me = False
    has_blocked_me = False
    if conversation_type == "private" and other_participant:
        is_blocked_by_me, has_blocked_me = await get_block_status(db, current_user_id, other_participant["id"])

    pref = (
        await db.execute(
            select(ConversationPreference).where(
                ConversationPreference.user_id == current_user_id,
                ConversationPreference.conversation_id == conversation.id,
            )
        )
    ).scalar_one_or_none()
    preferences = {
        "wallpaper": pref.wallpaper if pref else "default",
        "background_color": pref.background_color if pref else None,
        "bubble_style": pref.bubble_style if pref else "rounded",
        "font_size": pref.font_size if pref else "medium",
        "notifications_enabled": bool(pref.notifications_enabled) if pref else True,
    }

    return {
        "id": conversation.id,
        "conversation_type": conversation_type,
        "type": conversation_type,
        "participants": participant_ids,
        "participant_details": participants,
        "other_participant": other_participant,
        "group_name": conversation.group_name,
        "description": conversation.description,
        "latest_message": latest_message,
        "last_message_at": latest_message["created_at"] if latest_message else None,
        "unread_count": unread_count,
        "is_archived": current_user_id in [str(item) for item in (conversation.archived_by or [])],
        "is_blocked_by_me": is_blocked_by_me,
        "has_blocked_me": has_blocked_me,
        "disappearing_messages_enabled": bool(conversation.disappearing_duration_seconds and conversation.disappearing_duration_seconds > 0),
        "disappearing_duration_seconds": conversation.disappearing_duration_seconds,
        "disappearing_updated_by": conversation.disappearing_updated_by,
        "disappearing_updated_at": conversation.disappearing_updated_at,
        "preferences": preferences,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


@router.post(
    "/",
    status_code=201,
    summary="Create or open a private conversation",
    description="Start a one-to-one conversation with another registered user. Returns the existing conversation when the two users already have one, including the other participant's public profile.",
)
async def create_conversation(
    payload: ConversationCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    participant_id = parse_uuid(payload.participant_id, "participant_id")
    participant = (await db.execute(select(User).where(User.id == participant_id))).scalar_one_or_none()
    if not participant:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "Participant not found"})
    if participant.id == user.id:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARTICIPANT", "message": "You cannot create a conversation with yourself"},
        )

    participants = sorted([user.id, participant.id])
    participant_key = ":".join(participants)

    existing = (
        await db.execute(
            select(Conversation).where(
                Conversation.conversation_type == "private",
                Conversation.participant_key == participant_key,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return await conversation_response(db, existing, user.id)

    is_blocked_by_me, has_blocked_me = await get_block_status(db, user.id, participant.id)
    if is_blocked_by_me or has_blocked_me:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "USER_BLOCKED",
                "message": "Cannot start a new conversation while either user is blocked.",
            },
        )

    now = datetime.now(timezone.utc)
    conv = Conversation(
        conversation_type="private",
        participants=participants,
        group_name=None,
        participant_key=participant_key,
        administrators=[],
        archived_by=[],
        hidden_by=[],
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    try:
        await db.commit()
        await db.refresh(conv)
    except IntegrityError:
        await db.rollback()
        existing = (
            await db.execute(select(Conversation).where(Conversation.participant_key == participant_key))
        ).scalar_one_or_none()
        if not existing:
            raise
        return await conversation_response(db, existing, user.id)

    return await conversation_response(db, conv, user.id)


@router.get(
    "/",
    summary="List my conversations",
    description="Return only conversations where the authenticated user is a participant.",
)
async def list_conversations(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    all_convs = (
        await db.execute(select(Conversation).order_by(Conversation.updated_at.desc()))
    ).scalars().all()
    filtered = [
        conv
        for conv in all_convs
        if user.id in [str(x) for x in (conv.participants or [])]
        and user.id not in [str(x) for x in (conv.hidden_by or [])]
    ]
    sliced = filtered[(page - 1) * limit : page * limit]
    items = [await conversation_response(db, conv, user.id) for conv in sliced]
    return {"items": items, "page": page, "limit": limit}


@router.get("/{conversation_id}", summary="Get conversation details")
async def get_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    return await conversation_response(db, conversation, user.id)


@router.put("/{conversation_id}/archive", summary="Archive a conversation")
async def archive_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    archived = list(conversation.archived_by or [])
    if user.id not in archived:
        conversation.archived_by = [*archived, user.id]
        await db.commit()
    return {"message": "Conversation archived", "conversation_id": conversation_id}


@router.delete("/{conversation_id}/archive", summary="Restore an archived conversation")
async def restore_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    conversation.archived_by = [x for x in (conversation.archived_by or []) if x != user.id]
    await db.commit()
    return {"message": "Conversation restored", "conversation_id": conversation_id}


@router.delete("/{conversation_id}", summary="Hide a conversation")
async def hide_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    hidden = list(conversation.hidden_by or [])
    if user.id not in hidden:
        conversation.hidden_by = [*hidden, user.id]
        await db.commit()
    return {"message": "Conversation hidden", "conversation_id": conversation_id}


def _format_disappearing_duration(seconds: int) -> str:
    if seconds % 86400 == 0:
        days = seconds // 86400
        return f"{days} day{'s' if days != 1 else ''}"
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return f"{hours} hour{'s' if hours != 1 else ''}"
    mins = max(1, seconds // 60)
    return f"{mins} minute{'s' if mins != 1 else ''}"


@router.get("/{conversation_id}/disappearing-messages", summary="Get disappearing messages setting for a conversation")
async def get_disappearing_messages(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    duration = conversation.disappearing_duration_seconds
    return {
        "conversation_id": conversation.id,
        "disappearing_messages_enabled": bool(duration and duration > 0),
        "disappearing_duration_seconds": duration,
        "updated_by": conversation.disappearing_updated_by,
        "updated_at": conversation.disappearing_updated_at,
    }


@router.put("/{conversation_id}/disappearing-messages", summary="Configure disappearing messages for a conversation")
async def update_disappearing_messages(
    conversation_id: str,
    payload: DisappearingMessagesUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    duration = payload.duration_seconds if payload.duration_seconds and payload.duration_seconds > 0 else None
    now = datetime.now(timezone.utc)

    conversation.disappearing_duration_seconds = duration
    conversation.disappearing_updated_by = user.id
    conversation.disappearing_updated_at = now
    conversation.updated_at = now

    actor_name = user.full_name or user.username or "Someone"
    scope_note = (
        "all participants in this group"
        if conversation.conversation_type == "group"
        else "both participants in this conversation"
    )
    if duration:
        label = _format_disappearing_duration(duration)
        notice_text = (
            f"{actor_name} turned on disappearing messages ({label}). "
            f"New messages will expire after {label} for {scope_note}."
        )
    else:
        notice_text = f"{actor_name} turned off disappearing messages for {scope_note}."

    system_msg = Message(
        conversation_id=conversation.id,
        sender_id=user.id,
        message_type="system",
        content=notice_text,
        read_by=[user.id],
        delivered_to=[str(p) for p in (conversation.participants or [])],
        created_at=now,
        updated_at=now,
    )
    db.add(system_msg)
    await db.flush()
    conversation.last_message_id = system_msg.id
    conversation.last_message_at = now
    await db.commit()
    await db.refresh(system_msg)

    from app.routers.messages import detailed_message_response

    msg_payload = await detailed_message_response(db, system_msg)
    await manager.broadcast(
        conversation.id,
        {
            "event": "conversation.disappearing_updated",
            "data": {
                "conversation_id": conversation.id,
                "disappearing_duration_seconds": duration,
                "updated_by": user.id,
                "updated_at": now.isoformat(),
            },
        },
    )
    await manager.broadcast(conversation.id, {"event": "message.received", "data": msg_payload})

    return {
        "conversation_id": conversation.id,
        "disappearing_messages_enabled": bool(duration and duration > 0),
        "disappearing_duration_seconds": duration,
        "updated_by": user.id,
        "updated_at": now,
        "system_message": msg_payload,
    }


def _serialize_preferences(pref: ConversationPreference | None, conversation_id: str) -> dict:
    return {
        "conversation_id": conversation_id,
        "wallpaper": pref.wallpaper if pref else "default",
        "background_color": pref.background_color if pref else None,
        "bubble_style": pref.bubble_style if pref else "rounded",
        "font_size": pref.font_size if pref else "medium",
        "notifications_enabled": bool(pref.notifications_enabled) if pref else True,
    }


@router.get("/{conversation_id}/preferences", summary="Get my chat customization preferences for a conversation")
async def get_conversation_preferences(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    pref = (
        await db.execute(
            select(ConversationPreference).where(
                ConversationPreference.user_id == user.id,
                ConversationPreference.conversation_id == conversation.id,
            )
        )
    ).scalar_one_or_none()
    return _serialize_preferences(pref, conversation.id)


@router.put("/{conversation_id}/preferences", summary="Update my chat customization preferences for a conversation")
async def update_conversation_preferences(
    conversation_id: str,
    payload: ConversationPreferenceUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, conversation_id, user)
    pref = (
        await db.execute(
            select(ConversationPreference).where(
                ConversationPreference.user_id == user.id,
                ConversationPreference.conversation_id == conversation.id,
            )
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not pref:
        pref = ConversationPreference(
            user_id=user.id,
            conversation_id=conversation.id,
            updated_at=now,
        )
        db.add(pref)

    changes = payload.model_dump(exclude_unset=True)
    if "wallpaper" in changes and changes["wallpaper"] is not None:
        pref.wallpaper = changes["wallpaper"]
    if "background_color" in changes:
        pref.background_color = (changes["background_color"] or "").strip() or None
    if "bubble_style" in changes and changes["bubble_style"] is not None:
        pref.bubble_style = changes["bubble_style"]
    if "font_size" in changes and changes["font_size"] is not None:
        pref.font_size = changes["font_size"]
    if "notifications_enabled" in changes and changes["notifications_enabled"] is not None:
        pref.notifications_enabled = bool(changes["notifications_enabled"])
    pref.updated_at = now

    await db.commit()
    await db.refresh(pref)
    return _serialize_preferences(pref, conversation.id)
