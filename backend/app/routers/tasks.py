"""AI-04: Trackable Tasks router linked to source messages."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Message, User, UserTask
from app.routers.conversations import is_member
from app.schemas import TaskCreate, TaskUpdate
from app.security import get_current_user
from app.utils import parse_uuid

router = APIRouter(prefix="/api/tasks", tags=["TASKS"])


def _serialize_task(task: UserTask) -> dict:
    return {
        "id": task.id,
        "conversation_id": task.conversation_id,
        "source_message_id": task.source_message_id,
        "creator_id": task.creator_id,
        "assignee_id": task.assignee_id,
        "title": task.title,
        "description": task.description,
        "due_at": task.due_at,
        "reminder_at": task.reminder_at,
        "reminder_sent": task.reminder_sent,
        "status": task.status,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


@router.post("", status_code=201, summary="Create a task (optionally from a source message)")
async def create_task(
    payload: TaskCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv_id = None
    src_msg_id = None
    if payload.source_message_id:
        src_msg_id = parse_uuid(payload.source_message_id, "source_message_id")
        msg = (await db.execute(select(Message).where(Message.id == src_msg_id))).scalar_one_or_none()
        if not msg:
            raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Source message not found"})
        await is_member(db, msg.conversation_id, user)
        conv_id = msg.conversation_id
    elif payload.conversation_id:
        conv = await is_member(db, payload.conversation_id, user)
        conv_id = conv.id

    assignee_id = parse_uuid(payload.assignee_id, "assignee_id") if payload.assignee_id else user.id
    now = datetime.now(timezone.utc)
    task = UserTask(
        conversation_id=conv_id,
        source_message_id=src_msg_id,
        creator_id=user.id,
        assignee_id=assignee_id,
        title=payload.title.strip(),
        description=(payload.description or "").strip() or None,
        due_at=payload.due_at,
        reminder_at=payload.reminder_at,
        status="open",
        created_at=now,
        updated_at=now,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return _serialize_task(task)


@router.get("", summary="List tasks created by or assigned to me")
async def list_tasks(
    status: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(UserTask).where(or_(UserTask.creator_id == user.id, UserTask.assignee_id == user.id))
    if status:
        stmt = stmt.where(UserTask.status == status)
    rows = (await db.execute(stmt.order_by(UserTask.created_at.desc()))).scalars().all()
    return {"items": [_serialize_task(t) for t in rows]}


@router.patch("/{task_id}", summary="Update a task")
async def update_task(
    task_id: str,
    payload: TaskUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    tid = parse_uuid(task_id, "task_id")
    task = (await db.execute(select(UserTask).where(UserTask.id == tid))).scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail={"code": "TASK_NOT_FOUND", "message": "Task not found"})
    if task.creator_id != user.id and task.assignee_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Not authorized to modify this task"})
    changes = payload.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if k == "assignee_id" and v is not None:
            v = parse_uuid(v, "assignee_id")
        setattr(task, k, v)
    task.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(task)
    return _serialize_task(task)


@router.delete("/{task_id}", summary="Delete a task")
async def delete_task(
    task_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    tid = parse_uuid(task_id, "task_id")
    task = (await db.execute(select(UserTask).where(UserTask.id == tid))).scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail={"code": "TASK_NOT_FOUND", "message": "Task not found"})
    if task.creator_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only the task creator can delete this task"})
    await db.delete(task)
    await db.commit()
    return {"message": "Task deleted", "task_id": tid}
