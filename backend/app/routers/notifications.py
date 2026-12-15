from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Notification, User
from app.security import get_current_user
from app.utils import parse_uuid

router = APIRouter(prefix="/api/notifications", tags=["NOTIFICATIONS"])


@router.get("/", summary="Get notifications")
async def list_notifications(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    unread_only: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    stmt = stmt.order_by(Notification.created_at.desc()).offset((page - 1) * limit).limit(limit)
    result = await db.execute(stmt)
    items = [
        {
            "id": item.id,
            "user_id": item.user_id,
            "title": item.title,
            "body": item.body,
            "notification_type": item.notification_type,
            "read_at": item.read_at,
            "created_at": item.created_at,
        }
        for item in result.scalars().all()
    ]
    return {"items": items, "page": page, "limit": limit}


@router.put("/{notification_id}/read", summary="Mark notification as read")
async def mark_read(
    notification_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    notif_id = parse_uuid(notification_id, "notification_id")
    await db.execute(
        update(Notification)
        .where(Notification.id == notif_id, Notification.user_id == user.id)
        .values(read_at=datetime.now(timezone.utc))
    )
    await db.commit()
    return {"message": "Notification marked as read", "notification_id": notification_id}


@router.put("/read-all", summary="Mark all notifications as read")
async def mark_all_read(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(timezone.utc))
    )
    await db.commit()
    return {"message": "All notifications marked as read"}
