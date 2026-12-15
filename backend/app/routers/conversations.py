from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Attachment, Conversation, Message, User
from app.schemas import ConversationCreate
from app.security import get_current_user
from app.utils import parse_uuid, public_user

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
        participants = [public_user(item) for item in users]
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

    latest = None
    unread_count = 0
    for msg in msg_rows:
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
