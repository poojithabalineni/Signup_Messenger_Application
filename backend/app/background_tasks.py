import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models import Attachment, Conversation, Message, ScheduledMessage, User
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


async def _scheduled_messages_loop():
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await dispatch_due_scheduled_messages(db)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Error in scheduled messages loop")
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
