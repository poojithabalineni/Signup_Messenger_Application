"""COL-03: Personal Knowledge Vault router."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Attachment, AttachmentAccess, Message, User, VaultItem, VaultItemTag, VaultTag
from app.routers.conversations import is_member
from app.schemas import VaultItemCreate, VaultItemUpdate
from app.security import get_current_user
from app.services.security_service import enforce_message_action, get_message_permission_data, is_message_expired
from app.utils import parse_uuid

router = APIRouter(prefix="/api/vault", tags=["VAULT"])


async def _sync_tags(db: AsyncSession, user_id: str, item_id: str, raw_tags: list[str]) -> list[str]:
    clean_names = list(dict.fromkeys(t.strip().lower()[:40] for t in raw_tags if t and t.strip()))
    await db.execute(delete(VaultItemTag).where(VaultItemTag.item_id == item_id))
    for name in clean_names:
        tag = (
            await db.execute(select(VaultTag).where(VaultTag.user_id == user_id, VaultTag.name == name))
        ).scalar_one_or_none()
        if not tag:
            tag = VaultTag(user_id=user_id, name=name, created_at=datetime.now(timezone.utc))
            db.add(tag)
            await db.flush()
        db.add(VaultItemTag(item_id=item_id, tag_id=tag.id))
    return clean_names


async def _serialize_vault_item(db: AsyncSession, item: VaultItem) -> dict:
    tag_rows = (
        await db.execute(
            select(VaultTag.name)
            .join(VaultItemTag, VaultItemTag.tag_id == VaultTag.id)
            .where(VaultItemTag.item_id == item.id)
            .order_by(VaultTag.name.asc())
        )
    ).scalars().all()

    source_available = True
    content = item.content
    if item.source_message_id:
        msg = (await db.execute(select(Message).where(Message.id == item.source_message_id))).scalar_one_or_none()
        if not msg or msg.is_deleted or msg.is_deleted_for_everyone:
            source_available = False
            content = None
        else:
            perm = await get_message_permission_data(db, msg)
            if is_message_expired(msg, perm.get("expires_at")):
                source_available = False
                content = None
    attachment_revoked = False
    if item.attachment_id:
        acc = (
            await db.execute(select(AttachmentAccess).where(AttachmentAccess.attachment_id == item.attachment_id))
        ).scalar_one_or_none()
        att = (await db.execute(select(Attachment).where(Attachment.id == item.attachment_id))).scalar_one_or_none()
        if not att or att.deleted_at or (acc and acc.revoked_at is not None):
            attachment_revoked = True

    return {
        "id": item.id,
        "item_type": item.item_type,
        "title": item.title,
        "content": content,
        "url": item.url,
        "category": item.category,
        "tags": list(tag_rows),
        "source_conversation_id": item.source_conversation_id,
        "source_message_id": item.source_message_id,
        "attachment_id": item.attachment_id,
        "source_available": source_available,
        "attachment_revoked": attachment_revoked,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


@router.post("/items", status_code=201, summary="Add an item to your personal knowledge vault")
async def create_vault_item(
    payload: VaultItemCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    source_msg_id = parse_uuid(payload.source_message_id, "source_message_id") if payload.source_message_id else None
    source_conv_id = parse_uuid(payload.source_conversation_id, "source_conversation_id") if payload.source_conversation_id else None
    att_id = parse_uuid(payload.attachment_id, "attachment_id") if payload.attachment_id else None

    if source_msg_id:
        msg = (await db.execute(select(Message).where(Message.id == source_msg_id))).scalar_one_or_none()
        if not msg:
            raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Source message not found"})
        await is_member(db, msg.conversation_id, user)
        await enforce_message_action(db, msg, user.id, "save")
        source_conv_id = source_conv_id or msg.conversation_id
    if att_id:
        att = (await db.execute(select(Attachment).where(Attachment.id == att_id))).scalar_one_or_none()
        if not att:
            raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
        await is_member(db, att.conversation_id, user)

    now = datetime.now(timezone.utc)
    item = VaultItem(
        user_id=user.id,
        item_type=payload.item_type,
        title=payload.title.strip(),
        content=payload.content,
        url=payload.url,
        category=payload.category.strip().lower()[:60] or "general",
        source_conversation_id=source_conv_id,
        source_message_id=source_msg_id,
        attachment_id=att_id,
        created_at=now,
        updated_at=now,
    )
    db.add(item)
    await db.flush()
    await _sync_tags(db, user.id, item.id, payload.tags)
    await db.commit()
    await db.refresh(item)
    return await _serialize_vault_item(db, item)


@router.get("/items", summary="Search and list your personal knowledge vault items")
async def list_vault_items(
    q: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    tag: Optional[str] = Query(default=None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(VaultItem).where(VaultItem.user_id == user.id)
    if category:
        stmt = stmt.where(VaultItem.category == category.strip().lower())
    if tag:
        clean_tag = tag.strip().lower()
        stmt = stmt.join(VaultItemTag, VaultItemTag.item_id == VaultItem.id).join(
            VaultTag, VaultTag.id == VaultItemTag.tag_id
        ).where(VaultTag.name == clean_tag)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(VaultItem.title.ilike(pattern), VaultItem.content.ilike(pattern), VaultItem.url.ilike(pattern)))

    rows = (
        await db.execute(stmt.order_by(VaultItem.created_at.desc()).offset((page - 1) * limit).limit(limit))
    ).scalars().all()
    items = [await _serialize_vault_item(db, row) for row in rows]
    return {"items": items, "page": page, "limit": limit}


@router.patch("/items/{item_id}", summary="Update a vault item")
async def update_vault_item(
    item_id: str,
    payload: VaultItemUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    iid = parse_uuid(item_id, "item_id")
    item = (await db.execute(select(VaultItem).where(VaultItem.id == iid, VaultItem.user_id == user.id))).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "VAULT_ITEM_NOT_FOUND", "message": "Vault item not found"})
    changes = payload.model_dump(exclude_unset=True)
    if "title" in changes and changes["title"] is not None:
        item.title = changes["title"].strip()
    if "content" in changes:
        item.content = changes["content"]
    if "url" in changes:
        item.url = changes["url"]
    if "category" in changes and changes["category"] is not None:
        item.category = changes["category"].strip().lower()[:60]
    if "tags" in changes and changes["tags"] is not None:
        await _sync_tags(db, user.id, item.id, changes["tags"])
    item.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(item)
    return await _serialize_vault_item(db, item)


@router.delete("/items/{item_id}", summary="Delete a vault item")
async def delete_vault_item(
    item_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    iid = parse_uuid(item_id, "item_id")
    item = (await db.execute(select(VaultItem).where(VaultItem.id == iid, VaultItem.user_id == user.id))).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "VAULT_ITEM_NOT_FOUND", "message": "Vault item not found"})
    await db.delete(item)
    await db.commit()
    return {"message": "Vault item deleted", "item_id": iid}
