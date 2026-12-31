"""One-to-one WebRTC voice and video calling router, state machine, missed-call records, and call history."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import CallRecord, Conversation, Message, Notification, User
from app.routers.blocks import get_block_status
from app.routers.conversations import is_member
from app.schemas import CallCreate
from app.security import get_current_user
from app.utils import parse_uuid, public_user_for_viewer
from app.websocket_manager import manager

router = APIRouter(prefix="/api", tags=["CALLS"])

ACTIVE_CALL_STATUSES = ("initiating", "ringing", "accepted", "connecting", "connected")
ALLOWED_CALL_STATES = {
    "initiating",
    "ringing",
    "accepted",
    "connecting",
    "connected",
    "declined",
    "missed",
    "busy",
    "cancelled",
    "ended",
    "failed",
    "timed_out",
}


class CallStateUpdate(BaseModel):
    status: str


async def _serialize_call(db: AsyncSession, rec: CallRecord, viewer_id: str) -> dict:
    caller = (await db.execute(select(User).where(User.id == rec.caller_id))).scalar_one_or_none()
    callee = (await db.execute(select(User).where(User.id == rec.callee_id))).scalar_one_or_none()
    return {
        "id": rec.id,
        "conversation_id": rec.conversation_id,
        "caller_id": rec.caller_id,
        "callee_id": rec.callee_id,
        "caller": await public_user_for_viewer(db, caller, viewer_id) if caller else None,
        "callee": await public_user_for_viewer(db, callee, viewer_id) if callee else None,
        "call_type": rec.call_type,
        "status": rec.status,
        "started_at": rec.started_at,
        "answered_at": rec.answered_at,
        "ended_at": rec.ended_at,
        "duration_seconds": rec.duration_seconds,
        "created_at": rec.created_at,
    }


async def record_missed_call_notice(db: AsyncSession, rec: CallRecord) -> dict | None:
    """Persist a single missed-call system message and recipient notification."""
    caller = (await db.execute(select(User).where(User.id == rec.caller_id))).scalar_one_or_none()
    conv = (await db.execute(select(Conversation).where(Conversation.id == rec.conversation_id))).scalar_one_or_none()
    if not conv:
        return None
    caller_name = (caller.full_name or caller.username) if caller else "Someone"
    kind = "video" if rec.call_type == "video" else "voice"
    notice_text = f"Missed {kind} call from {caller_name}."
    now = datetime.now(timezone.utc)

    msg = Message(
        conversation_id=conv.id,
        sender_id=rec.caller_id,
        message_type="system",
        content=notice_text,
        read_by=[rec.caller_id],
        delivered_to=[str(p) for p in (conv.participants or [])],
        created_at=now,
        updated_at=now,
    )
    db.add(msg)
    await db.flush()
    conv.last_message_id = msg.id
    conv.last_message_at = now
    conv.updated_at = now

    db.add(
        Notification(
            user_id=rec.callee_id,
            title=f"Missed {kind} call",
            body=notice_text,
            notification_type="missed_call",
            created_at=now,
        )
    )
    await db.commit()
    await db.refresh(msg)

    from app.routers.messages import detailed_message_response

    payload = await detailed_message_response(db, msg)
    await manager.broadcast(conv.id, {"event": "message.received", "data": payload})
    await manager.send_to_user_global(rec.callee_id, {"event": "call.missed", "data": {"call_id": rec.id, "conversation_id": conv.id, "message": notice_text, "call_type": kind}})
    return payload


@router.get("/calls/ice-servers", summary="Return configured WebRTC STUN/TURN ICE servers")
async def get_ice_servers(user: User = Depends(get_current_user)):
    servers = []
    if settings.stun_urls:
        servers.append({"urls": settings.stun_urls})
    if settings.turn_url:
        turn_entry = {"urls": [settings.turn_url]}
        if settings.turn_username:
            turn_entry["username"] = settings.turn_username
        if settings.turn_credential:
            turn_entry["credential"] = settings.turn_credential
        servers.append(turn_entry)
    return {"ice_servers": servers, "has_turn": bool(settings.turn_url)}


@router.get("/calls/history", summary="List call history for the current user")
async def list_call_history(
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(CallRecord)
            .where(or_(CallRecord.caller_id == user.id, CallRecord.callee_id == user.id))
            .order_by(CallRecord.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    items = [await _serialize_call(db, r, user.id) for r in rows]
    return {"items": items}


@router.post("/conversations/{conversation_id}/calls", status_code=201, summary="Start a 1:1 voice or video call")
async def start_call(
    conversation_id: str,
    payload: CallCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    is_group_call = (conv.conversation_type or "private") != "private"
    participants = [str(p) for p in (conv.participants or []) if str(p) != user.id]
    if not participants:
        raise HTTPException(status_code=400, detail={"code": "NO_CALLEE", "message": "No recipients found for this call."})

    if not is_group_call:
        callee_id = participants[0]
        is_blocked_by_me, has_blocked_me = await get_block_status(db, user.id, callee_id)
        if is_blocked_by_me or has_blocked_me:
            raise HTTPException(status_code=403, detail={"code": "USER_BLOCKED", "message": "Cannot call a blocked user."})

        busy = (
            await db.execute(
                select(CallRecord.id).where(
                    or_(CallRecord.caller_id == callee_id, CallRecord.callee_id == callee_id),
                    CallRecord.status.in_(ACTIVE_CALL_STATUSES),
                ).limit(1)
            )
        ).scalar_one_or_none()
        if busy:
            raise HTTPException(status_code=409, detail={"code": "USER_BUSY", "message": "The recipient is currently in another call."})

    now = datetime.now(timezone.utc)
    primary_callee = participants[0]
    rec = CallRecord(
        conversation_id=conv.id,
        caller_id=user.id,
        callee_id=primary_callee,
        call_type=payload.call_type,
        status="ringing",
        started_at=now,
        created_at=now,
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)

    delivered_total = 0
    for target_id in participants:
        callee_payload = await _serialize_call(db, rec, target_id)
        callee_payload["is_group"] = is_group_call
        callee_payload["group_name"] = conv.group_name if is_group_call else None
        callee_payload["participant_count"] = len(participants) + 1
        delivered_sessions = await manager.send_to_user_global(
            target_id,
            {"event": "call.incoming", "data": callee_payload},
        )
        delivered_total += delivered_sessions
    if delivered_total == 0:
        fallback_payload = await _serialize_call(db, rec, primary_callee)
        fallback_payload["is_group"] = is_group_call
        fallback_payload["group_name"] = conv.group_name if is_group_call else None
        fallback_payload["participant_count"] = len(participants) + 1
        await manager.broadcast(conv.id, {"event": "call.incoming", "data": fallback_payload}, skip_user_id=user.id)

    caller_payload = await _serialize_call(db, rec, user.id)
    caller_payload["is_group"] = is_group_call
    caller_payload["group_name"] = conv.group_name if is_group_call else None
    caller_payload["participant_count"] = len(participants) + 1
    caller_payload["recipient_online"] = delivered_total > 0
    caller_payload["ring_timeout_seconds"] = settings.call_ring_timeout_seconds
    return caller_payload


@router.post("/calls/{call_id}/accept", summary="Accept an incoming call (atomic, prevents duplicate accept)")
async def accept_call(
    call_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cid = parse_uuid(call_id, "call_id")
    rec = (await db.execute(select(CallRecord).where(CallRecord.id == cid))).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail={"code": "CALL_NOT_FOUND", "message": "Call not found"})
    if rec.callee_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only the callee can accept this call"})

    now = datetime.now(timezone.utc)
    claim = await db.execute(
        update(CallRecord)
        .where(CallRecord.id == cid, CallRecord.status.in_(["initiating", "ringing"]))
        .values(status="accepted", answered_at=now)
    )
    await db.commit()
    if claim.rowcount != 1:
        fresh = (await db.execute(select(CallRecord).where(CallRecord.id == cid))).scalar_one_or_none()
        raise HTTPException(
            status_code=409,
            detail={"code": "INVALID_CALL_STATE", "message": f"Call is already {fresh.status if fresh else 'closed'}"},
        )

    await db.refresh(rec)
    serialized = await _serialize_call(db, rec, user.id)
    # Notify caller AND all other devices/tabs of the callee so ringing stops everywhere else
    await manager.send_to_user_global(rec.caller_id, {"event": "call.accepted", "data": serialized})
    await manager.send_to_user_global(rec.callee_id, {"event": "call.accepted", "data": serialized})
    return serialized


@router.post("/calls/{call_id}/decline", summary="Decline an incoming call")
async def decline_call(
    call_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cid = parse_uuid(call_id, "call_id")
    rec = (await db.execute(select(CallRecord).where(CallRecord.id == cid))).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail={"code": "CALL_NOT_FOUND", "message": "Call not found"})
    if rec.callee_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only the callee can decline this call"})

    now = datetime.now(timezone.utc)
    claim = await db.execute(
        update(CallRecord)
        .where(CallRecord.id == cid, CallRecord.status.in_(["initiating", "ringing"]))
        .values(status="declined", ended_at=now)
    )
    await db.commit()
    if claim.rowcount != 1:
        raise HTTPException(status_code=409, detail={"code": "INVALID_CALL_STATE", "message": "Call can no longer be declined"})

    await db.refresh(rec)
    serialized = await _serialize_call(db, rec, user.id)
    await manager.send_to_user_global(rec.caller_id, {"event": "call.declined", "data": serialized})
    await manager.send_to_user_global(rec.callee_id, {"event": "call.declined", "data": serialized})
    return serialized


@router.post("/calls/{call_id}/state", summary="Update validated WebRTC connection state")
async def update_call_state(
    call_id: str,
    payload: CallStateUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.status not in ALLOWED_CALL_STATES:
        raise HTTPException(status_code=400, detail={"code": "INVALID_CALL_STATE", "message": "Unsupported call status"})
    cid = parse_uuid(call_id, "call_id")
    rec = (await db.execute(select(CallRecord).where(CallRecord.id == cid))).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail={"code": "CALL_NOT_FOUND", "message": "Call not found"})
    if user.id not in (rec.caller_id, rec.callee_id):
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "You are not part of this call"})
    if payload.status in ("connecting", "connected", "failed") and rec.status in ("accepted", "connecting", "connected"):
        rec.status = payload.status
        await db.commit()
        await db.refresh(rec)
    serialized = await _serialize_call(db, rec, user.id)
    await manager.send_to_user_global(rec.caller_id, {"event": "call.state", "data": serialized})
    await manager.send_to_user_global(rec.callee_id, {"event": "call.state", "data": serialized})
    return serialized


@router.post("/calls/{call_id}/end", summary="End or cancel an active call")
async def end_call(
    call_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cid = parse_uuid(call_id, "call_id")
    rec = (await db.execute(select(CallRecord).where(CallRecord.id == cid))).scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail={"code": "CALL_NOT_FOUND", "message": "Call not found"})
    if user.id not in (rec.caller_id, rec.callee_id):
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "You are not part of this call"})

    now = datetime.now(timezone.utc)
    was_ringing = rec.status in ("initiating", "ringing")
    next_status = "missed" if was_ringing else ("ended" if rec.status not in ("declined", "ended", "missed", "failed", "cancelled", "timed_out") else rec.status)

    claim = await db.execute(
        update(CallRecord)
        .where(CallRecord.id == cid, CallRecord.status.in_(ACTIVE_CALL_STATUSES))
        .values(status=next_status, ended_at=now)
    )
    await db.commit()
    await db.refresh(rec)

    if claim.rowcount == 1:
        if rec.answered_at:
            ans = rec.answered_at if rec.answered_at.tzinfo else rec.answered_at.replace(tzinfo=timezone.utc)
            rec.duration_seconds = max(0, int((now - ans).total_seconds()))
            await db.commit()
        if was_ringing and next_status == "missed":
            await record_missed_call_notice(db, rec)

    serialized = await _serialize_call(db, rec, user.id)
    await manager.send_to_user_global(rec.caller_id, {"event": "call.ended", "data": serialized})
    await manager.send_to_user_global(rec.callee_id, {"event": "call.ended", "data": serialized})
    return serialized
