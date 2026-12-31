"""COL-01: Shared Chat Workspaces router."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import ChatWorkspace, User, WorkspaceActivity, WorkspaceItem
from app.routers.conversations import is_member
from app.schemas import WorkspaceCreate, WorkspaceItemCreate, WorkspaceItemUpdate
from app.security import get_current_user
from app.utils import parse_uuid
from app.websocket_manager import manager

router = APIRouter(prefix="/api", tags=["WORKSPACES"])


def _serialize_item(item: WorkspaceItem) -> dict:
    return {
        "id": item.id,
        "workspace_id": item.workspace_id,
        "item_type": item.item_type,
        "title": item.title,
        "content": item.content,
        "url": item.url,
        "source_message_id": item.source_message_id,
        "attachment_id": item.attachment_id,
        "due_at": item.due_at,
        "status": item.status,
        "created_by": item.created_by,
        "updated_by": item.updated_by,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


async def _get_workspace_for_member(db: AsyncSession, workspace_id: str, user: User) -> ChatWorkspace:
    wid = parse_uuid(workspace_id, "workspace_id")
    ws = (await db.execute(select(ChatWorkspace).where(ChatWorkspace.id == wid))).scalar_one_or_none()
    if not ws:
        raise HTTPException(status_code=404, detail={"code": "WORKSPACE_NOT_FOUND", "message": "Workspace not found"})
    await is_member(db, ws.conversation_id, user)
    return ws


@router.get("/conversations/{conversation_id}/workspace", summary="Get conversation shared workspace")
async def get_workspace(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    ws = (await db.execute(select(ChatWorkspace).where(ChatWorkspace.conversation_id == conv.id))).scalar_one_or_none()
    if not ws:
        return {"workspace": None, "items": [], "activity": []}

    items = (
        await db.execute(
            select(WorkspaceItem).where(WorkspaceItem.workspace_id == ws.id).order_by(WorkspaceItem.created_at.desc())
        )
    ).scalars().all()
    activity = (
        await db.execute(
            select(WorkspaceActivity)
            .where(WorkspaceActivity.workspace_id == ws.id)
            .order_by(WorkspaceActivity.created_at.desc())
            .limit(30)
        )
    ).scalars().all()
    return {
        "workspace": {
            "id": ws.id,
            "conversation_id": ws.conversation_id,
            "title": ws.title,
            "description": ws.description,
            "is_archived": ws.is_archived,
            "created_by": ws.created_by,
            "created_at": ws.created_at,
            "updated_at": ws.updated_at,
        },
        "items": [_serialize_item(i) for i in items],
        "activity": [
            {"id": a.id, "actor_id": a.actor_id, "action": a.action, "summary": a.summary, "created_at": a.created_at}
            for a in activity
        ],
    }


@router.post("/conversations/{conversation_id}/workspace", status_code=201, summary="Create a shared workspace for a conversation")
async def create_workspace(
    conversation_id: str,
    payload: WorkspaceCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    existing = (await db.execute(select(ChatWorkspace).where(ChatWorkspace.conversation_id == conv.id))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail={"code": "WORKSPACE_EXISTS", "message": "This conversation already has a workspace"})
    now = datetime.now(timezone.utc)
    ws = ChatWorkspace(
        conversation_id=conv.id,
        title=payload.title.strip(),
        description=(payload.description or "").strip() or None,
        created_by=user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(ws)
    await db.flush()
    db.add(
        WorkspaceActivity(
            workspace_id=ws.id,
            actor_id=user.id,
            action="workspace.created",
            summary=f"{user.full_name or user.username} created workspace '{ws.title}'",
            created_at=now,
        )
    )
    await db.commit()
    await db.refresh(ws)
    result = {
        "id": ws.id,
        "conversation_id": ws.conversation_id,
        "title": ws.title,
        "description": ws.description,
        "is_archived": ws.is_archived,
        "created_by": ws.created_by,
        "created_at": ws.created_at,
        "updated_at": ws.updated_at,
    }
    await manager.broadcast(conv.id, {"event": "workspace.updated", "data": result})
    return result


@router.post("/workspaces/{workspace_id}/items", status_code=201, summary="Add an item to a workspace")
async def create_workspace_item(
    workspace_id: str,
    payload: WorkspaceItemCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ws = await _get_workspace_for_member(db, workspace_id, user)
    now = datetime.now(timezone.utc)
    item = WorkspaceItem(
        workspace_id=ws.id,
        item_type=payload.item_type,
        title=payload.title.strip(),
        content=payload.content,
        url=payload.url,
        source_message_id=parse_uuid(payload.source_message_id, "source_message_id") if payload.source_message_id else None,
        attachment_id=parse_uuid(payload.attachment_id, "attachment_id") if payload.attachment_id else None,
        due_at=payload.due_at,
        status="active",
        created_by=user.id,
        updated_by=user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(item)
    await db.flush()
    db.add(
        WorkspaceActivity(
            workspace_id=ws.id,
            actor_id=user.id,
            action="item.created",
            summary=f"{user.full_name or user.username} added {item.item_type} '{item.title}'",
            created_at=now,
        )
    )
    await db.commit()
    await db.refresh(item)
    serialized = _serialize_item(item)
    await manager.broadcast(ws.conversation_id, {"event": "workspace.item_created", "data": serialized})
    return serialized


@router.patch("/workspaces/{workspace_id}/items/{item_id}", summary="Update a workspace item")
async def update_workspace_item(
    workspace_id: str,
    item_id: str,
    payload: WorkspaceItemUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ws = await _get_workspace_for_member(db, workspace_id, user)
    iid = parse_uuid(item_id, "item_id")
    item = (
        await db.execute(select(WorkspaceItem).where(WorkspaceItem.id == iid, WorkspaceItem.workspace_id == ws.id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "ITEM_NOT_FOUND", "message": "Workspace item not found"})
    changes = payload.model_dump(exclude_unset=True)
    for key, val in changes.items():
        setattr(item, key, val)
    item.updated_by = user.id
    item.updated_at = datetime.now(timezone.utc)
    db.add(
        WorkspaceActivity(
            workspace_id=ws.id,
            actor_id=user.id,
            action="item.updated",
            summary=f"{user.full_name or user.username} updated '{item.title}'",
            created_at=item.updated_at,
        )
    )
    await db.commit()
    await db.refresh(item)
    serialized = _serialize_item(item)
    await manager.broadcast(ws.conversation_id, {"event": "workspace.item_updated", "data": serialized})
    return serialized


@router.delete("/workspaces/{workspace_id}/items/{item_id}", summary="Delete a workspace item")
async def delete_workspace_item(
    workspace_id: str,
    item_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ws = await _get_workspace_for_member(db, workspace_id, user)
    iid = parse_uuid(item_id, "item_id")
    item = (
        await db.execute(select(WorkspaceItem).where(WorkspaceItem.id == iid, WorkspaceItem.workspace_id == ws.id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "ITEM_NOT_FOUND", "message": "Workspace item not found"})
    title = item.title
    await db.delete(item)
    db.add(
        WorkspaceActivity(
            workspace_id=ws.id,
            actor_id=user.id,
            action="item.deleted",
            summary=f"{user.full_name or user.username} removed '{title}'",
            created_at=datetime.now(timezone.utc),
        )
    )
    await db.commit()
    await manager.broadcast(ws.conversation_id, {"event": "workspace.item_deleted", "data": {"workspace_id": ws.id, "item_id": iid}})
    return {"message": "Workspace item deleted", "item_id": iid}
