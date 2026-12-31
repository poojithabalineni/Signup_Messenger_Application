import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal
from app.models import Attachment, CallRecord, CheckIn, CheckInRecipient, Conversation, ConversationEvent, Message, Notification, ScheduledMessage, User
from app.routers.attachments import safe_stored_path
from app.routers.blocks import ensure_not_blocked_in_conversation
from app.routers.messages import create_message
from app.websocket_manager import manager

logger = logging.getLogger(__name__)

_cleanup_task: Optional[asyncio.Task] = None
_scheduler_task: Optional[asyncio.Task] = None


async def purge_expired_messages(db: AsyncSession) -> int:
    """Delete expired disappearing messages, safely clean up unreferenced media files, and notify clients."""
    now = datetime.now(timezone.utc)
    expired_messages = (
        await db.execute(
            select(Message).where(Message.expires_at.is_not(None), Message.expires_at <= now)
        )
    ).scalars().all()
    if not expired_messages:
        return 0

    by_conversation: dict[str, list[str]] = {}
    attachment_ids: set[str] = set()
    expired_ids: list[str] = []

    for msg in expired_messages:
        expired_ids.append(msg.id)
        by_conversation.setdefault(msg.conversation_id, []).append(msg.id)
        if msg.attachment_id:
            attachment_ids.add(msg.attachment_id)

    await db.execute(delete(Message).where(Message.id.in_(expired_ids)))
    await db.flush()

    for att_id in attachment_ids:
        still_referenced = (
            await db.execute(
                select(Message.id).where(Message.attachment_id == att_id).limit(1)
            )
        ).scalar_one_or_none()
        if still_referenced:
            continue
        att = (await db.execute(select(Attachment).where(Attachment.id == att_id))).scalar_one_or_none()
        if att and not att.deleted_at:
            att.deleted_at = now
            att.deleted_by = None
            try:
                path = safe_stored_path(att)
                if path.is_file():
                    path.unlink()
            except (OSError, HTTPException):
                logger.warning("Could not unlink expired attachment file %s", att.id)

    # Refresh last_message_id for affected conversations
    for conv_id in by_conversation:
        conv = (await db.execute(select(Conversation).where(Conversation.id == conv_id))).scalar_one_or_none()
        if conv and conv.last_message_id in by_conversation[conv_id]:
            latest = (
                await db.execute(
                    select(Message)
                    .where(Message.conversation_id == conv_id)
                    .order_by(Message.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            conv.last_message_id = latest.id if latest else None
            conv.last_message_at = latest.created_at if latest else None

    await db.commit()
    logger.info("Purged %d expired disappearing message(s) across %d conversation(s)", len(expired_ids), len(by_conversation))

    for conv_id, msg_ids in by_conversation.items():
        await manager.broadcast(
            conv_id,
            {
                "event": "message.expired",
                "data": {"conversation_id": conv_id, "message_ids": msg_ids},
            },
        )
    return len(expired_ids)


async def dispatch_due_scheduled_messages(db: AsyncSession) -> int:
    """Deliver due scheduled messages exactly once and broadcast via WebSocket."""
    now = datetime.now(timezone.utc)
    due_rows = (
        await db.execute(
            select(ScheduledMessage)
            .where(ScheduledMessage.status == "pending", ScheduledMessage.scheduled_for <= now)
            .order_by(ScheduledMessage.scheduled_for.asc())
        )
    ).scalars().all()
    if not due_rows:
        return 0

    sent_count = 0
    for item in due_rows:
        item_id = item.id
        conv_id = item.conversation_id
        sender_id = item.sender_id
        item_content = item.content
        item_reply_to = item.reply_to

        claim = await db.execute(
            update(ScheduledMessage)
            .where(ScheduledMessage.id == item_id, ScheduledMessage.status == "pending")
            .values(status="processing", updated_at=now)
        )
        await db.commit()
        if claim.rowcount != 1:
            continue

        conv = (await db.execute(select(Conversation).where(Conversation.id == conv_id))).scalar_one_or_none()
        sender = (await db.execute(select(User).where(User.id == sender_id))).scalar_one_or_none()
        if not conv or not sender or sender.id not in {str(p) for p in (conv.participants or [])}:
            await db.execute(
                update(ScheduledMessage)
                .where(ScheduledMessage.id == item_id)
                .values(status="failed", error_message="Conversation or sender unavailable", updated_at=datetime.now(timezone.utc))
            )
            await db.commit()
            continue

        try:
            await ensure_not_blocked_in_conversation(db, conv, sender.id)
            created = await create_message(
                db,
                conv,
                sender,
                item_content,
                message_type="text",
                reply_to=item_reply_to,
            )
            await db.execute(
                update(ScheduledMessage)
                .where(ScheduledMessage.id == item_id)
                .values(
                    status="sent",
                    sent_message_id=created["id"],
                    sent_at=datetime.now(timezone.utc),
                    updated_at=datetime.now(timezone.utc),
                )
            )
            await db.commit()
            sent_count += 1
        except (SQLAlchemyError, HTTPException, ValueError) as exc:
            logger.exception("Failed to send scheduled message %s", item_id)
            await db.rollback()
            await db.execute(
                update(ScheduledMessage)
                .where(ScheduledMessage.id == item_id)
                .values(status="failed", error_message=str(exc)[:280], updated_at=datetime.now(timezone.utc))
            )
            await db.commit()

    return sent_count


_DISAPPEARING_CLEANUP_LOCK_ID = 84729103


async def process_overdue_check_ins(db: AsyncSession) -> int:
    """Escalate overdue safety check-ins idempotently, notifying each selected recipient at most once."""
    now = datetime.now(timezone.utc)
    overdue_items = (
        await db.execute(
            select(CheckIn).where(CheckIn.status == "active", CheckIn.deadline_at <= now)
        )
    ).scalars().all()
    notified_count = 0
    for item in overdue_items:
        item.status = "overdue"
        recips = (
            await db.execute(
                select(CheckInRecipient).where(
                    CheckInRecipient.check_in_id == item.id,
                    CheckInRecipient.notified_at.is_(None),
                )
            )
        ).scalars().all()
        for r in recips:
            r.notified_at = now
            db.add(
                Notification(
                    user_id=r.recipient_id,
                    title="Safety Check-in Overdue",
                    body=f"A trusted contact missed their check-in deadline: {item.title}",
                    notification_type="safety_alert",
                    created_at=now,
                )
            )
            notified_count += 1
    if overdue_items:
        await db.commit()
    return notified_count


async def _disappearing_cleanup_loop():
    while True:
        try:
            async with AsyncSessionLocal() as db:
                bind = db.get_bind()
                is_postgres = bind is not None and bind.dialect.name == "postgresql"
                if is_postgres:
                    acquired = (
                        await db.execute(text("SELECT pg_try_advisory_lock(:lock_id)"), {"lock_id": _DISAPPEARING_CLEANUP_LOCK_ID})
                    ).scalar()
                    if not acquired:
                        await asyncio.sleep(10)
                        continue
                try:
                    await purge_expired_messages(db)
                except Exception:
                    await db.rollback()
                    raise
                finally:
                    if is_postgres:
                        try:
                            await db.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": _DISAPPEARING_CLEANUP_LOCK_ID})
                            await db.commit()
                        except SQLAlchemyError:
                            await db.rollback()
                            logger.warning("Failed to release disappearing cleanup advisory lock")
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Error in disappearing messages cleanup loop")
        await asyncio.sleep(10)


async def dispatch_due_timeline_events(db: AsyncSession) -> int:
    """Trigger due timeline events and reminders exactly once, even when clients are offline."""
    now = datetime.now(timezone.utc)
    fired = 0

    # 1. Process pre-event reminders
    reminder_rows = (
        await db.execute(
            select(ConversationEvent).where(
                ConversationEvent.status == "confirmed",
                ConversationEvent.reminder_minutes_before.is_not(None),
                ConversationEvent.reminded_at.is_(None),
                ConversationEvent.triggered_at.is_(None),
            )
        )
    ).scalars().all()

    for evt in reminder_rows:
        evt_at = evt.event_at if evt.event_at.tzinfo else evt.event_at.replace(tzinfo=timezone.utc)
        remind_at = evt_at - timedelta(minutes=evt.reminder_minutes_before or 0)
        if remind_at > now or evt_at <= now:
            continue
        claim = await db.execute(
            update(ConversationEvent)
            .where(ConversationEvent.id == evt.id, ConversationEvent.reminded_at.is_(None))
            .values(reminded_at=now, updated_at=now)
        )
        await db.commit()
        if claim.rowcount != 1:
            continue
        conv = (await db.execute(select(Conversation).where(Conversation.id == evt.conversation_id))).scalar_one_or_none()
        if not conv:
            continue
        msg = Message(
            conversation_id=conv.id,
            sender_id=evt.created_by,
            message_type="system",
            content=f"⏰ Reminder: '{evt.title}' starts in {evt.reminder_minutes_before} min ({evt_at.strftime('%Y-%m-%d %H:%M UTC')}).",
            read_by=[],
            delivered_to=[str(p) for p in (conv.participants or [])],
            created_at=now,
            updated_at=now,
        )
        db.add(msg)
        conv.last_message_id = msg.id
        conv.last_message_at = now
        await db.commit()
        await db.refresh(msg)
        from app.routers.messages import detailed_message_response

        await manager.broadcast(conv.id, {"event": "message.received", "data": await detailed_message_response(db, msg)})

    # 2. Trigger events that have reached their scheduled time
    due_rows = (
        await db.execute(
            select(ConversationEvent).where(
                ConversationEvent.status.in_(["confirmed"]),
                ConversationEvent.triggered_at.is_(None),
                ConversationEvent.event_at <= now,
            ).order_by(ConversationEvent.event_at.asc())
        )
    ).scalars().all()

    for evt in due_rows:
        claim = await db.execute(
            update(ConversationEvent)
            .where(
                ConversationEvent.id == evt.id,
                ConversationEvent.triggered_at.is_(None),
                ConversationEvent.status == "confirmed",
            )
            .values(triggered_at=now, status="due", updated_at=now)
        )
        await db.commit()
        if claim.rowcount != 1:
            continue

        conv = (await db.execute(select(Conversation).where(Conversation.id == evt.conversation_id))).scalar_one_or_none()
        if not conv:
            continue
        participants = [str(p) for p in (conv.participants or [])]
        notice = f"🔔 Event due now: {evt.title}"
        if evt.description:
            notice += f" — {evt.description}"
        msg = Message(
            conversation_id=conv.id,
            sender_id=evt.created_by,
            message_type="system",
            content=notice,
            read_by=[],
            delivered_to=participants,
            created_at=now,
            updated_at=now,
        )
        db.add(msg)
        await db.flush()
        conv.last_message_id = msg.id
        conv.last_message_at = now
        conv.updated_at = now

        if evt.linked_message_id:
            linked = (await db.execute(select(Message).where(Message.id == evt.linked_message_id))).scalar_one_or_none()
            if linked:
                evt_dt = evt.event_at if evt.event_at.tzinfo else evt.event_at.replace(tzinfo=timezone.utc)
                linked.content = f"🔔 [EXPIRED] {evt.event_type.title()}: {evt.title} — {evt_dt.strftime('%Y-%m-%d %H:%M UTC')}"
                linked.is_pinned = False
                linked.pinned_at = None
                linked.updated_at = now

        for pid in participants:
            db.add(
                Notification(
                    user_id=pid,
                    title=f"Event Due: {evt.title}",
                    body=evt.description or f"Scheduled event '{evt.title}' has reached its time.",
                    notification_type="timeline_event",
                    created_at=now,
                )
            )
        await db.commit()
        await db.refresh(msg)
        fired += 1

        from app.routers.messages import detailed_message_response
        from app.routers.timeline import _serialize_event

        msg_payload = await detailed_message_response(db, msg)
        evt_fresh = (await db.execute(select(ConversationEvent).where(ConversationEvent.id == evt.id))).scalar_one_or_none()
        await manager.broadcast(conv.id, {"event": "message.received", "data": msg_payload})
        if evt_fresh:
            await manager.broadcast(conv.id, {"event": "timeline.updated", "data": await _serialize_event(db, evt_fresh)})

    return fired


async def expire_ringing_calls(db: AsyncSession) -> int:
    """Transition unanswered ringing calls past timeout to 'missed' exactly once and emit notices."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.call_ring_timeout_seconds)
    stale_calls = (
        await db.execute(
            select(CallRecord).where(
                CallRecord.status.in_(["initiating", "ringing"]),
                CallRecord.started_at <= cutoff,
            )
        )
    ).scalars().all()
    if not stale_calls:
        return 0

    from app.routers.calls import _serialize_call, record_missed_call_notice

    expired_count = 0
    now = datetime.now(timezone.utc)
    for rec in stale_calls:
        claim = await db.execute(
            update(CallRecord)
            .where(CallRecord.id == rec.id, CallRecord.status.in_(["initiating", "ringing"]))
            .values(status="missed", ended_at=now)
        )
        await db.commit()
        if claim.rowcount != 1:
            continue
        await db.refresh(rec)
        await record_missed_call_notice(db, rec)
        serialized = await _serialize_call(db, rec, rec.caller_id)
        await manager.send_to_user_global(rec.caller_id, {"event": "call.ended", "data": serialized})
        await manager.send_to_user_global(rec.callee_id, {"event": "call.ended", "data": serialized})
        expired_count += 1
    return expired_count


async def _scheduled_messages_loop():
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await dispatch_due_scheduled_messages(db)
            async with AsyncSessionLocal() as db:
                await dispatch_due_timeline_events(db)
            async with AsyncSessionLocal() as db:
                await expire_ringing_calls(db)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Error in scheduled messages/events/calls loop")
        await asyncio.sleep(5)


def start_background_jobs() -> None:
    global _cleanup_task, _scheduler_task
    if _cleanup_task is None or _cleanup_task.done():
        _cleanup_task = asyncio.create_task(_disappearing_cleanup_loop())
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = asyncio.create_task(_scheduled_messages_loop())


async def stop_background_jobs() -> None:
    global _cleanup_task, _scheduler_task
    for task in (_cleanup_task, _scheduler_task):
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    _cleanup_task = None
    _scheduler_task = None
