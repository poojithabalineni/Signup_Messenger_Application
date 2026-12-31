"""COL-06: Conversation Timeline and Event View router with chat cards, pinning, and scheduled triggers."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import ConversationEvent, Message, User
from app.routers.conversations import is_member
from app.schemas import TimelineEventCreate, TimelineEventUpdate
from app.security import get_current_user
from app.utils import parse_uuid
from app.websocket_manager import manager

router = APIRouter(prefix="/api", tags=["TIMELINE"])


async def _serialize_event(db: AsyncSession, evt: ConversationEvent) -> dict:
    source_available = True
    if evt.source_message_id:
        msg = (await db.execute(select(Message).where(Message.id == evt.source_message_id))).scalar_one_or_none()
        if not msg or msg.is_deleted or msg.is_deleted_for_everyone:
            source_available = False
    return {
        "id": evt.id,
        "conversation_id": evt.conversation_id,
        "event_type": evt.event_type,
        "source_message_id": evt.source_message_id if source_available else None,
        "source_available": source_available,
        "linked_message_id": evt.linked_message_id,
        "title": evt.title,
        "description": evt.description,
        "event_at": evt.event_at,
        "reminder_minutes_before": evt.reminder_minutes_before,
        "reminded_at": evt.reminded_at,
        "triggered_at": evt.triggered_at,
        "origin": evt.origin,
        "status": evt.status,
        "created_by": evt.created_by,
        "created_at": evt.created_at,
        "updated_at": evt.updated_at,
    }


@router.get("/conversations/{conversation_id}/timeline", summary="Get chronological timeline events")
async def list_timeline_events(
    conversation_id: str,
    status: Optional[str] = Query(default=None),
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    stmt = select(ConversationEvent).where(ConversationEvent.conversation_id == conv.id)
    if status:
        stmt = stmt.where(ConversationEvent.status == status)
    else:
        stmt = stmt.where(ConversationEvent.status != "dismissed")
    rows = (await db.execute(stmt.order_by(ConversationEvent.event_at.asc()).limit(limit))).scalars().all()
    items = [await _serialize_event(db, r) for r in rows]
    return {"items": items}


@router.post("/conversations/{conversation_id}/timeline", status_code=201, summary="Create a timeline event")
async def create_timeline_event(
    conversation_id: str,
    payload: TimelineEventCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    source_msg_id = None
    if payload.source_message_id:
        source_msg_id = parse_uuid(payload.source_message_id, "source_message_id")
        msg = (
            await db.execute(
                select(Message).where(Message.id == source_msg_id, Message.conversation_id == conv.id)
            )
        ).scalar_one_or_none()
        if not msg:
            raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Source message not found in this conversation"})

    now = datetime.now(timezone.utc)
    event_at_utc = payload.event_at if payload.event_at.tzinfo else payload.event_at.replace(tzinfo=timezone.utc)
    event_at_utc = event_at_utc.astimezone(timezone.utc)

    evt = ConversationEvent(
        conversation_id=conv.id,
        event_type=payload.event_type,
        source_message_id=source_msg_id,
        title=payload.title.strip(),
        description=(payload.description or "").strip() or None,
        event_at=event_at_utc,
        reminder_minutes_before=payload.reminder_minutes_before,
        origin="manual",
        status="confirmed",
        created_by=user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(evt)
    await db.flush()

    # Create a corresponding event card message in the chat timeline and pin it if requested
    when_utc_str = event_at_utc.strftime("%Y-%m-%d %H:%M UTC")
    card_content = f"📅 {payload.event_type.title()}: {evt.title} — scheduled for {when_utc_str}"
    if evt.description:
        card_content += f"\n{evt.description}"

    card_msg = Message(
        conversation_id=conv.id,
        sender_id=user.id,
        message_type="system",
        content=card_content,
        read_by=[user.id],
        delivered_to=[str(p) for p in (conv.participants or [])],
        is_pinned=bool(payload.pin_to_chat),
        pinned_at=now if payload.pin_to_chat else None,
        pinned_by=user.id if payload.pin_to_chat else None,
        created_at=now,
        updated_at=now,
    )
    db.add(card_msg)
    await db.flush()
    evt.linked_message_id = card_msg.id
    conv.last_message_id = card_msg.id
    conv.last_message_at = now
    conv.updated_at = now

    await db.commit()
    await db.refresh(evt)
    await db.refresh(card_msg)

    from app.routers.messages import detailed_message_response

    serialized = await _serialize_event(db, evt)
    card_payload = await detailed_message_response(db, card_msg)
    await manager.broadcast(conv.id, {"event": "message.received", "data": card_payload})
    await manager.broadcast(conv.id, {"event": "timeline.updated", "data": serialized})
    if payload.pin_to_chat:
        await manager.broadcast(
            conv.id,
            {"event": "message.pinned", "data": {"message_id": card_msg.id, "conversation_id": conv.id, "is_pinned": True, "pinned_by": user.id}},
        )
    return serialized


@router.patch("/timeline/events/{event_id}", summary="Update, reschedule, complete, or cancel a timeline event")
async def update_timeline_event(
    event_id: str,
    payload: TimelineEventUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    eid = parse_uuid(event_id, "event_id")
    evt = (await db.execute(select(ConversationEvent).where(ConversationEvent.id == eid))).scalar_one_or_none()
    if not evt:
        raise HTTPException(status_code=404, detail={"code": "EVENT_NOT_FOUND", "message": "Timeline event not found"})
    await is_member(db, evt.conversation_id, user)
    changes = payload.model_dump(exclude_unset=True)
    now = datetime.now(timezone.utc)

    if "event_at" in changes and changes["event_at"] is not None:
        val = changes["event_at"]
        val = val if val.tzinfo else val.replace(tzinfo=timezone.utc)
        val = val.astimezone(timezone.utc)
        changes["event_at"] = val
        # Rescheduling into the future resets trigger/reminder flags so it fires cleanly once
        if val > now:
            evt.triggered_at = None
            evt.reminded_at = None
            if evt.status in ("due", "started"):
                evt.status = "confirmed"

    if "reminder_minutes_before" in changes:
        changes["reminder_minutes_before"] = changes["reminder_minutes_before"] or None

    for key, val in changes.items():
        setattr(evt, key, val)
    evt.updated_at = now

    # Keep linked pinned chat card content updated when title/time/status changes
    if evt.linked_message_id:
        linked = (await db.execute(select(Message).where(Message.id == evt.linked_message_id))).scalar_one_or_none()
        if linked:
            evt_dt = evt.event_at if evt.event_at.tzinfo else evt.event_at.replace(tzinfo=timezone.utc)
            linked.content = f"📅 [{evt.status.upper()}] {evt.event_type.title()}: {evt.title} — {evt_dt.strftime('%Y-%m-%d %H:%M UTC')}"
            if evt.status in ("completed", "cancelled", "dismissed"):
                linked.is_pinned = False
                linked.pinned_at = None
            linked.updated_at = now

    await db.commit()
    await db.refresh(evt)
    serialized = await _serialize_event(db, evt)
    await manager.broadcast(evt.conversation_id, {"event": "timeline.updated", "data": serialized})
    return serialized


@router.delete("/timeline/events/{event_id}", summary="Delete a timeline event")
async def delete_timeline_event(
    event_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    eid = parse_uuid(event_id, "event_id")
    evt = (await db.execute(select(ConversationEvent).where(ConversationEvent.id == eid))).scalar_one_or_none()
    if not evt:
        raise HTTPException(status_code=404, detail={"code": "EVENT_NOT_FOUND", "message": "Timeline event not found"})
    await is_member(db, evt.conversation_id, user)
    conv_id = evt.conversation_id
    if evt.linked_message_id:
        linked = (await db.execute(select(Message).where(Message.id == evt.linked_message_id))).scalar_one_or_none()
        if linked and linked.is_pinned:
            linked.is_pinned = False
            linked.pinned_at = None
    await db.delete(evt)
    await db.commit()
    await manager.broadcast(conv_id, {"event": "timeline.deleted", "data": {"event_id": eid, "conversation_id": conv_id}})
    return {"message": "Timeline event deleted", "event_id": eid}
