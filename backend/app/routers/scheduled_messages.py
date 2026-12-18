from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import ScheduledMessage, User
from app.routers.blocks import ensure_not_blocked_in_conversation
from app.routers.conversations import is_member
from app.schemas import ScheduledMessageCreate, ScheduledMessageUpdate
from app.security import get_current_user
from app.utils import parse_uuid

router = APIRouter(prefix="/api/scheduled-messages", tags=["SCHEDULED MESSAGES"])


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def scheduled_message_response(item: ScheduledMessage) -> dict:
    return {
        "id": item.id,
        "conversation_id": item.conversation_id,
        "sender_id": item.sender_id,
        "content": item.content,
        "reply_to": item.reply_to,
        "scheduled_for": item.scheduled_for,
        "timezone_name": item.timezone_name,
        "status": item.status,
        "sent_message_id": item.sent_message_id,
        "sent_at": item.sent_at,
        "error_message": item.error_message,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


@router.post("/", status_code=201, summary="Schedule a message for future delivery")
async def create_scheduled_message(
    payload: ScheduledMessageCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await is_member(db, payload.conversation_id, user)
    await ensure_not_blocked_in_conversation(db, conversation, user.id)
    now = datetime.now(timezone.utc)
    scheduled_utc = _ensure_utc(payload.scheduled_for)
    if scheduled_utc <= now:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_SCHEDULE_TIME", "message": "Scheduled time must be in the future"},
        )

    reply_to = parse_uuid(payload.reply_to, "reply_to") if payload.reply_to else None
    item = ScheduledMessage(
        conversation_id=conversation.id,
        sender_id=user.id,
        content=payload.content,
        reply_to=reply_to,
        scheduled_for=scheduled_utc,
        timezone_name=payload.timezone_name,
        status="pending",
        created_at=now,
        updated_at=now,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return scheduled_message_response(item)


@router.get("/", summary="List scheduled messages for the current user")
async def list_scheduled_messages(
    conversation_id: Optional[str] = Query(default=None),
    status: str = Query(default="pending"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ScheduledMessage).where(ScheduledMessage.sender_id == user.id)
    if conversation_id:
        conv_uuid = parse_uuid(conversation_id, "conversation_id")
        stmt = stmt.where(ScheduledMessage.conversation_id == conv_uuid)
    if status != "all":
        stmt = stmt.where(ScheduledMessage.status == status)
    rows = (await db.execute(stmt.order_by(ScheduledMessage.scheduled_for.asc()))).scalars().all()
    return {"items": [scheduled_message_response(item) for item in rows]}


@router.put("/{scheduled_id}", summary="Edit or reschedule a pending scheduled message")
async def update_scheduled_message(
    scheduled_id: str,
    payload: ScheduledMessageUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sched_uuid = parse_uuid(scheduled_id, "scheduled_id")
    item = (await db.execute(select(ScheduledMessage).where(ScheduledMessage.id == sched_uuid))).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "SCHEDULED_NOT_FOUND", "message": "Scheduled message not found"})
    if item.sender_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "You can only edit your own scheduled messages"})
    if item.status != "pending":
        raise HTTPException(status_code=400, detail={"code": "NOT_PENDING", "message": "Only pending scheduled messages can be edited"})

    now = datetime.now(timezone.utc)
    if payload.content is not None:
        item.content = payload.content
    if payload.scheduled_for is not None:
        scheduled_utc = _ensure_utc(payload.scheduled_for)
        if scheduled_utc <= now:
            raise HTTPException(
                status_code=422,
                detail={"code": "INVALID_SCHEDULE_TIME", "message": "Scheduled time must be in the future"},
            )
        item.scheduled_for = scheduled_utc
    if payload.timezone_name is not None:
        item.timezone_name = payload.timezone_name
    item.updated_at = now
    await db.commit()
    await db.refresh(item)
    return scheduled_message_response(item)


@router.delete("/{scheduled_id}", summary="Cancel and delete a pending scheduled message")
async def delete_scheduled_message(
    scheduled_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sched_uuid = parse_uuid(scheduled_id, "scheduled_id")
    item = (await db.execute(select(ScheduledMessage).where(ScheduledMessage.id == sched_uuid))).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "SCHEDULED_NOT_FOUND", "message": "Scheduled message not found"})
    if item.sender_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "You can only delete your own scheduled messages"})
    if item.status != "pending":
        raise HTTPException(status_code=400, detail={"code": "NOT_PENDING", "message": "Only pending scheduled messages can be cancelled"})

    await db.delete(item)
    await db.commit()
    return {"message": "Scheduled message cancelled"}
