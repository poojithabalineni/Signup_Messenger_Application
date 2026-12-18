from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import BlockedUser, Conversation, User
from app.security import get_current_user
from app.utils import parse_uuid, public_user
from app.websocket_manager import manager

router = APIRouter(prefix="/api/blocks", tags=["BLOCKS"])


async def get_block_status(db: AsyncSession, user_a: str, user_b: str) -> tuple[bool, bool]:
    """Return (a_blocked_b, b_blocked_a)."""
    rows = (
        await db.execute(
            select(BlockedUser).where(
                or_(
                    and_(BlockedUser.blocker_id == user_a, BlockedUser.blocked_id == user_b),
                    and_(BlockedUser.blocker_id == user_b, BlockedUser.blocked_id == user_a),
                )
            )
        )
    ).scalars().all()
    a_blocked_b = any(r.blocker_id == user_a and r.blocked_id == user_b for r in rows)
    b_blocked_a = any(r.blocker_id == user_b and r.blocked_id == user_a for r in rows)
    return a_blocked_b, b_blocked_a


async def ensure_not_blocked_in_conversation(
    db: AsyncSession, conversation: Conversation, sender_id: str
) -> None:
    if (conversation.conversation_type or "private") != "private":
        return
    participants = [str(p) for p in (conversation.participants or [])]
    other_ids = [p for p in participants if p != sender_id]
    if not other_ids:
        return
    a_blocked_b, b_blocked_a = await get_block_status(db, sender_id, other_ids[0])
    if a_blocked_b:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "USER_BLOCKED",
                "message": "You have blocked this user. Unblock them to send messages.",
            },
        )
    if b_blocked_a:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "USER_BLOCKED",
                "message": "You cannot send messages to this user.",
            },
        )


async def _notify_private_conversation_block(
    db: AsyncSession, user_a: str, user_b: str, event_name: str, blocker_id: str, blocked_id: str
) -> None:
    key = ":".join(sorted([user_a, user_b]))
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.participant_key == key)
        )
    ).scalar_one_or_none()
    if conv:
        await manager.broadcast(
            conv.id,
            {
                "event": event_name,
                "data": {
                    "conversation_id": conv.id,
                    "blocker_id": blocker_id,
                    "blocked_id": blocked_id,
                },
            },
        )


@router.get("/", summary="List users blocked by the current user")
async def list_blocked_users(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(BlockedUser)
            .where(BlockedUser.blocker_id == user.id)
            .order_by(BlockedUser.created_at.desc())
        )
    ).scalars().all()
    blocked_ids = [r.blocked_id for r in rows]
    users_by_id: dict[str, User] = {}
    if blocked_ids:
        users = (await db.execute(select(User).where(User.id.in_(blocked_ids)))).scalars().all()
        users_by_id = {u.id: u for u in users}
    items = [
        {
            "id": r.id,
            "blocked_id": r.blocked_id,
            "blocked_user": public_user(users_by_id[r.blocked_id]) if r.blocked_id in users_by_id else None,
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return {"items": items}


@router.get("/status/{target_user_id}", summary="Check block status with another user")
async def block_status(
    target_user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target_uuid = parse_uuid(target_user_id, "user_id")
    is_blocked_by_me, has_blocked_me = await get_block_status(db, user.id, target_uuid)
    return {
        "target_user_id": target_uuid,
        "is_blocked_by_me": is_blocked_by_me,
        "has_blocked_me": has_blocked_me,
    }


@router.post("/{target_user_id}", status_code=201, summary="Block a user")
async def block_user(
    target_user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target_uuid = parse_uuid(target_user_id, "user_id")
    if target_uuid == user.id:
        raise HTTPException(status_code=400, detail={"code": "CANNOT_BLOCK_SELF", "message": "You cannot block yourself"})
    target = (await db.execute(select(User).where(User.id == target_uuid))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "User not found"})

    existing = (
        await db.execute(
            select(BlockedUser).where(
                BlockedUser.blocker_id == user.id,
                BlockedUser.blocked_id == target_uuid,
            )
        )
    ).scalar_one_or_none()
    if not existing:
        existing = BlockedUser(
            blocker_id=user.id,
            blocked_id=target_uuid,
            created_at=datetime.now(timezone.utc),
        )
        db.add(existing)
        await db.commit()
        await db.refresh(existing)

    await _notify_private_conversation_block(db, user.id, target_uuid, "user.blocked", user.id, target_uuid)
    return {
        "message": f"Blocked {target.full_name or target.username}",
        "blocked_id": target_uuid,
        "is_blocked_by_me": True,
    }


@router.delete("/{target_user_id}", summary="Unblock a user")
async def unblock_user(
    target_user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target_uuid = parse_uuid(target_user_id, "user_id")
    await db.execute(
        delete(BlockedUser).where(
            BlockedUser.blocker_id == user.id,
            BlockedUser.blocked_id == target_uuid,
        )
    )
    await db.commit()
    await _notify_private_conversation_block(db, user.id, target_uuid, "user.unblocked", user.id, target_uuid)
    return {
        "message": "User unblocked",
        "blocked_id": target_uuid,
        "is_blocked_by_me": False,
    }
