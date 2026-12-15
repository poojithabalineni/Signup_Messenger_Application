from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Contact, User
from app.schemas import MemberRequest
from app.security import get_current_user
from app.utils import parse_uuid, public_user

router = APIRouter(prefix="/api/contacts", tags=["CONTACTS"])


@router.post("/", status_code=201, summary="Add a contact")
async def add_contact(
    payload: MemberRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    contact_id = parse_uuid(payload.user_id, "user_id")
    result = await db.execute(select(User).where(User.id == contact_id))
    contact = result.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "User not found"})
    if contact_id == user.id:
        raise HTTPException(status_code=400, detail={"code": "INVALID_CONTACT", "message": "You cannot add yourself"})

    existing = await db.execute(
        select(Contact).where(Contact.owner_id == user.id, Contact.contact_id == contact.id)
    )
    if not existing.scalar_one_or_none():
        db.add(Contact(owner_id=user.id, contact_id=contact.id, created_at=datetime.now(timezone.utc)))
        await db.commit()

    return {"message": "Contact added", "user": public_user(contact)}


@router.get("/", summary="List contacts")
async def list_contacts(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(User)
        .join(Contact, Contact.contact_id == User.id)
        .where(Contact.owner_id == user.id)
    )
    items = [public_user(contact) for contact in result.scalars().all()]
    return {"items": items, "total": len(items)}


@router.delete("/{user_id}", summary="Remove a contact")
async def remove_contact(
    user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target_id = parse_uuid(user_id, "user_id")
    await db.execute(
        delete(Contact).where(Contact.owner_id == user.id, Contact.contact_id == target_id)
    )
    await db.commit()
    return {"message": "Contact removed", "user_id": user_id}
