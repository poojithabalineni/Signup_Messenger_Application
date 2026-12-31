"""E2EE public-key registry router (ECDH P-256). Private keys never touch the backend."""

import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User, UserDeviceKey
from app.security import get_current_user
from app.utils import parse_uuid

router = APIRouter(prefix="/api/e2ee", tags=["E2EE"])


class DeviceKeyUpload(BaseModel):
    device_id: str = Field(min_length=4, max_length=64)
    public_key_jwk: dict


def _compute_fingerprint(jwk: dict) -> str:
    canonical = json.dumps({"crv": jwk.get("crv"), "kty": jwk.get("kty"), "x": jwk.get("x"), "y": jwk.get("y")}, sort_keys=True)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()
    return " ".join(digest[i : i + 4] for i in range(0, 32, 4))


@router.put("/keys", summary="Register or rotate this device's public ECDH P-256 key")
async def upsert_device_key(
    payload: DeviceKeyUpload,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    jwk = payload.public_key_jwk
    # Strictly reject private key material ('d' parameter in JWK)
    if "d" in jwk:
        raise HTTPException(
            status_code=400,
            detail={"code": "PRIVATE_KEY_REJECTED", "message": "Private keys must never be uploaded to the server."},
        )
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256" or not jwk.get("x") or not jwk.get("y"):
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PUBLIC_KEY", "message": "Expected a valid ECDH P-256 public JWK."},
        )

    safe_jwk = {"kty": "EC", "crv": "P-256", "x": jwk["x"], "y": jwk["y"]}
    fp = _compute_fingerprint(safe_jwk)
    now = datetime.now(timezone.utc)
    existing = (
        await db.execute(
            select(UserDeviceKey).where(
                UserDeviceKey.user_id == user.id,
                UserDeviceKey.device_id == payload.device_id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.public_key_jwk = safe_jwk
        existing.fingerprint = fp
        existing.revoked_at = None
        existing.updated_at = now
    else:
        existing = UserDeviceKey(
            user_id=user.id,
            device_id=payload.device_id,
            public_key_jwk=safe_jwk,
            fingerprint=fp,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    await db.commit()
    return {"device_id": existing.device_id, "fingerprint": fp, "public_key_jwk": safe_jwk}


@router.get("/keys/{user_id}", summary="Fetch active public device keys for a user")
async def get_user_device_keys(
    user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    uid = parse_uuid(user_id, "user_id")
    rows = (
        await db.execute(
            select(UserDeviceKey).where(
                UserDeviceKey.user_id == uid,
                UserDeviceKey.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    return {
        "user_id": uid,
        "devices": [
            {
                "device_id": r.device_id,
                "public_key_jwk": r.public_key_jwk,
                "fingerprint": r.fingerprint,
                "updated_at": r.updated_at,
            }
            for r in rows
        ],
    }


@router.delete("/keys/{device_id}", summary="Revoke a device's public key")
async def revoke_device_key(
    device_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(UserDeviceKey).where(
                UserDeviceKey.user_id == user.id,
                UserDeviceKey.device_id == device_id,
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "KEY_NOT_FOUND", "message": "Device key not found"})
    row.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    return {"revoked": True, "device_id": device_id}
