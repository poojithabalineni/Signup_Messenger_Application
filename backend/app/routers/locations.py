"""Location sharing router: current and live opt-in location messages."""

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Conversation, LocationMessage, Message, User
from app.routers.conversations import is_member
from app.schemas import LocationMessageCreate, LocationMessageUpdate
from app.security import get_current_user
from app.utils import parse_uuid
from app.websocket_manager import manager

router = APIRouter(prefix="/api", tags=["LOCATIONS"])


def serialize_location(loc: LocationMessage) -> dict:
    now = datetime.now(timezone.utc)
    expires_at = loc.expires_at
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    is_active = bool(loc.is_live and not loc.stopped_at and (expires_at is None or expires_at > now))
    return {
        "id": loc.id,
        "conversation_id": loc.conversation_id,
        "message_id": loc.message_id,
        "sender_id": loc.sender_id,
        "is_live": loc.is_live,
        "is_active": is_active,
        "latitude": loc.latitude,
        "longitude": loc.longitude,
        "accuracy": loc.accuracy,
        "label": loc.label,
        "expires_at": loc.expires_at,
        "stopped_at": loc.stopped_at,
        "last_updated_at": loc.last_updated_at,
        "created_at": loc.created_at,
    }


@router.post("/conversations/{conversation_id}/location", status_code=201, summary="Share current or live location")
async def share_location(
    conversation_id: str,
    payload: LocationMessageCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    now = datetime.now(timezone.utc)
    duration_min = payload.duration_minutes or 60
    expires_at = (now + timedelta(minutes=duration_min)) if payload.is_live else None

    msg_expires_at = None
    if conv.disappearing_duration_seconds and conv.disappearing_duration_seconds > 0:
        msg_expires_at = now + timedelta(seconds=conv.disappearing_duration_seconds)

    label = (payload.label or "").strip() or ("Live location" if payload.is_live else "Shared location")
    msg = Message(
        conversation_id=conv.id,
        sender_id=user.id,
        message_type="location",
        content=label,
        read_by=[user.id],
        delivered_to=[str(p) for p in (conv.participants or [])],
        expires_at=msg_expires_at,
        created_at=now,
        updated_at=now,
    )
    db.add(msg)
    await db.flush()

    loc = LocationMessage(
        conversation_id=conv.id,
        message_id=msg.id,
        sender_id=user.id,
        is_live=payload.is_live,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy=payload.accuracy,
        label=label,
        expires_at=expires_at,
        last_updated_at=now,
        created_at=now,
    )
    db.add(loc)
    conv.last_message_id = msg.id
    conv.last_message_at = now
    conv.updated_at = now
    await db.commit()
    await db.refresh(msg)
    await db.refresh(loc)

    from app.routers.messages import detailed_message_response

    msg_payload = await detailed_message_response(db, msg)
    msg_payload["location"] = serialize_location(loc)
    await manager.broadcast(conv.id, {"event": "message.received", "data": msg_payload})
    return msg_payload


@router.get("/locations/{location_id}", summary="Get a shared location (participant only)")
async def get_location(
    location_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    lid = parse_uuid(location_id, "location_id")
    loc = (await db.execute(select(LocationMessage).where(LocationMessage.id == lid))).scalar_one_or_none()
    if not loc:
        raise HTTPException(status_code=404, detail={"code": "LOCATION_NOT_FOUND", "message": "Location not found"})
    await is_member(db, loc.conversation_id, user)
    return serialize_location(loc)


@router.patch("/locations/{location_id}", summary="Update coordinates of an active live location")
async def update_live_location(
    location_id: str,
    payload: LocationMessageUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    lid = parse_uuid(location_id, "location_id")
    loc = (await db.execute(select(LocationMessage).where(LocationMessage.id == lid))).scalar_one_or_none()
    if not loc:
        raise HTTPException(status_code=404, detail={"code": "LOCATION_NOT_FOUND", "message": "Location not found"})
    if loc.sender_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only the sender can update live location"})
    if not loc.is_live:
        raise HTTPException(status_code=400, detail={"code": "NOT_LIVE_LOCATION", "message": "Only live locations can be updated"})
    now = datetime.now(timezone.utc)
    expires_at = loc.expires_at
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if loc.stopped_at or (expires_at and expires_at <= now):
        raise HTTPException(status_code=409, detail={"code": "LOCATION_EXPIRED", "message": "Live location sharing has ended"})

    loc.latitude = payload.latitude
    loc.longitude = payload.longitude
    loc.accuracy = payload.accuracy
    loc.last_updated_at = now
    await db.commit()
    await db.refresh(loc)
    serialized = serialize_location(loc)
    await manager.broadcast(loc.conversation_id, {"event": "location.updated", "data": serialized})
    return serialized


@router.post("/locations/{location_id}/stop", summary="Stop sharing a live location")
async def stop_live_location(
    location_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    lid = parse_uuid(location_id, "location_id")
    loc = (await db.execute(select(LocationMessage).where(LocationMessage.id == lid))).scalar_one_or_none()
    if not loc:
        raise HTTPException(status_code=404, detail={"code": "LOCATION_NOT_FOUND", "message": "Location not found"})
    if loc.sender_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only the sender can stop live location"})
    now = datetime.now(timezone.utc)
    if not loc.stopped_at:
        loc.stopped_at = now
        loc.last_updated_at = now
        await db.commit()
        await db.refresh(loc)
    serialized = serialize_location(loc)
    await manager.broadcast(loc.conversation_id, {"event": "location.stopped", "data": serialized})
    return serialized
