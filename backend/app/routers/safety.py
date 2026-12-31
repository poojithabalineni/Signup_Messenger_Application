"""SAFE-01: Opt-In Smart Safety Check-ins router."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import CheckIn, CheckInRecipient, LocationShareGrant, User
from app.schemas import CheckInCreate
from app.security import get_current_user
from app.utils import parse_uuid

router = APIRouter(prefix="/api/check-ins", tags=["SAFETY CHECK-INS"])


async def _serialize_check_in(db: AsyncSession, item: CheckIn) -> dict:
    recips = (await db.execute(select(CheckInRecipient).where(CheckInRecipient.check_in_id == item.id))).scalars().all()
    grants = (await db.execute(select(LocationShareGrant).where(LocationShareGrant.check_in_id == item.id))).scalars().all()
    return {
        "id": item.id,
        "creator_id": item.creator_id,
        "title": item.title,
        "note": item.note,
        "deadline_at": item.deadline_at,
        "status": item.status,
        "location_enabled": item.location_enabled,
        "acknowledged_at": item.acknowledged_at,
        "cancelled_at": item.cancelled_at,
        "recipient_ids": [r.recipient_id for r in recips],
        "location_grants": [
            {
                "id": g.id,
                "recipient_id": g.recipient_id,
                "expires_at": g.expires_at,
                "revoked_at": g.revoked_at,
            }
            for g in grants
        ],
        "created_at": item.created_at,
    }


@router.post("", status_code=201, summary="Create an opt-in safety check-in")
async def create_check_in(
    payload: CheckInCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    deadline = payload.deadline_at if payload.deadline_at.tzinfo else payload.deadline_at.replace(tzinfo=timezone.utc)
    if deadline <= now:
        raise HTTPException(status_code=422, detail={"code": "INVALID_DEADLINE", "message": "Check-in deadline must be in the future"})

    recipient_ids = list(dict.fromkeys(parse_uuid(rid, "recipient_id") for rid in payload.recipient_ids if rid != user.id))
    if not recipient_ids:
        raise HTTPException(status_code=422, detail={"code": "INVALID_RECIPIENTS", "message": "Select at least one trusted contact"})

    check_in = CheckIn(
        creator_id=user.id,
        title=payload.title.strip(),
        note=(payload.note or "").strip() or None,
        deadline_at=deadline,
        status="active",
        location_enabled=bool(payload.location_enabled),
        created_at=now,
    )
    db.add(check_in)
    await db.flush()

    loc_expires = now + timedelta(minutes=payload.location_expires_minutes)
    for rid in recipient_ids:
        db.add(CheckInRecipient(check_in_id=check_in.id, recipient_id=rid, created_at=now))
        if payload.location_enabled:
            db.add(
                LocationShareGrant(
                    check_in_id=check_in.id,
                    owner_id=user.id,
                    recipient_id=rid,
                    expires_at=loc_expires,
                    created_at=now,
                )
            )
    await db.commit()
    await db.refresh(check_in)
    return await _serialize_check_in(db, check_in)


@router.get("", summary="List my safety check-ins")
async def list_check_ins(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(select(CheckIn).where(CheckIn.creator_id == user.id).order_by(CheckIn.created_at.desc()))
    ).scalars().all()
    items = [await _serialize_check_in(db, r) for r in rows]
    return {"items": items}


@router.post("/{check_in_id}/acknowledge", summary="Acknowledge a safety check-in (I am safe)")
async def acknowledge_check_in(
    check_in_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cid = parse_uuid(check_in_id, "check_in_id")
    item = (await db.execute(select(CheckIn).where(CheckIn.id == cid))).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "CHECK_IN_NOT_FOUND", "message": "Check-in not found"})
    if item.creator_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only the creator can acknowledge this check-in"})
    if item.status == "cancelled":
        raise HTTPException(status_code=409, detail={"code": "CHECK_IN_CANCELLED", "message": "Check-in was cancelled"})
    now = datetime.now(timezone.utc)
    item.status = "acknowledged"
    item.acknowledged_at = now
    # Automatically revoke active location share grants once acknowledged
    grants = (
        await db.execute(
            select(LocationShareGrant).where(
                LocationShareGrant.check_in_id == item.id,
                LocationShareGrant.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    for g in grants:
        g.revoked_at = now
    await db.commit()
    await db.refresh(item)
    return await _serialize_check_in(db, item)


@router.post("/{check_in_id}/cancel", summary="Cancel a safety check-in and revoke any location sharing")
async def cancel_check_in(
    check_in_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cid = parse_uuid(check_in_id, "check_in_id")
    item = (await db.execute(select(CheckIn).where(CheckIn.id == cid))).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail={"code": "CHECK_IN_NOT_FOUND", "message": "Check-in not found"})
    if item.creator_id != user.id:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only the creator can cancel this check-in"})
    now = datetime.now(timezone.utc)
    item.status = "cancelled"
    item.cancelled_at = now
    grants = (
        await db.execute(
            select(LocationShareGrant).where(
                LocationShareGrant.check_in_id == item.id,
                LocationShareGrant.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    for g in grants:
        g.revoked_at = now
    await db.commit()
    await db.refresh(item)
    return await _serialize_check_in(db, item)
