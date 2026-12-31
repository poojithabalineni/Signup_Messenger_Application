import hashlib
import logging
import mimetypes
import secrets
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.database import get_db
from app.models import AccountRecoveryCode, Attachment, AttachmentAccess, BlockedUser, ProfilePicture, RefreshToken, SecurityActivity, User
from app.routers.attachments import (
    ALLOWED_FILE_TYPES,
    CANONICAL_MIME_TYPES,
    GENERIC_MIME_TYPES,
    safe_stored_path,
    validate_file_signature,
)
from app.schemas import ChangePasswordRequest, PrivacySettingsUpdate, UpdateProfileRequest
from app.security import get_current_user, hash_password, revoke_all_user_refresh_tokens, verify_password
from app.services.security_service import record_security_activity
from app.utils import can_view_field, parse_uuid, public_user, public_user_for_viewer
from app.websocket_manager import manager

router = APIRouter(prefix="/api/users", tags=["USERS"])
logger = logging.getLogger(__name__)
PROFILE_PICTURE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


async def delete_profile_picture_record(db: AsyncSession, picture_id: str) -> None:
    try:
        picture_uuid = parse_uuid(picture_id, "profile_picture_id")
    except HTTPException:
        return
    result = await db.execute(select(ProfilePicture).where(ProfilePicture.id == picture_uuid))
    picture = result.scalar_one_or_none()
    if not picture:
        return
    stored_filename = picture.stored_filename
    await db.execute(delete(ProfilePicture).where(ProfilePicture.id == picture_uuid))
    await db.commit()
    try:
        path = safe_stored_path({"stored_filename": stored_filename})
        if path.is_file():
            path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        logger.exception("Could not remove replaced profile picture %s", picture_id)


async def publish_profile_update(user: User) -> None:
    await manager.broadcast_all(
        {
            "event": "user.profile_updated",
            "data": {"user": public_user(user)},
        }
    )


@router.get("/", summary="List registered users")
async def list_users(
    search: str = "",
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).where(User.id != user.id)
    count_stmt = select(func.count()).select_from(User).where(User.id != user.id)
    if search:
        pattern = f"%{search}%"
        condition = or_(User.full_name.ilike(pattern), User.username.ilike(pattern))
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)

    stmt = stmt.offset((page - 1) * limit).limit(limit)
    result = await db.execute(stmt)
    items = [await public_user_for_viewer(db, item, user.id) for item in result.scalars().all()]
    total = (await db.execute(count_stmt)).scalar_one()
    return {"items": items, "total": total, "page": page, "limit": limit}


@router.get("/me", summary="Get my profile")
async def my_profile(user: User = Depends(get_current_user)):
    return public_user(user, include_email=True)


@router.post("/me/profile-picture", summary="Upload or replace my profile picture")
async def upload_profile_picture(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    original_name = Path((file.filename or "profile-picture").replace("\\", "/")).name
    suffix = Path(original_name).suffix.lower()
    if suffix not in PROFILE_PICTURE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail={"code": "UNSUPPORTED_PROFILE_PICTURE", "message": "Use a JPG, JPEG, PNG, or WEBP image"},
        )

    expected_mimes = ALLOWED_FILE_TYPES[suffix]
    mime_type = (file.content_type or mimetypes.guess_type(original_name)[0] or "application/octet-stream").lower()
    if mime_type not in expected_mimes and mime_type not in GENERIC_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail={"code": "PROFILE_PICTURE_MIME_MISMATCH", "message": "The image content type does not match its extension"},
        )

    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"profile-{secrets.token_hex(16)}{suffix}"
    path = settings.upload_dir.resolve() / stored_name
    digest = hashlib.sha256()
    file_size = 0
    picture_id = None
    committed = False
    previous_picture_id = user.profile_picture_id
    try:
        with path.open("xb") as destination:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                file_size += len(chunk)
                if file_size > settings.max_profile_picture_size:
                    raise HTTPException(
                        status_code=413,
                        detail={"code": "PROFILE_PICTURE_TOO_LARGE", "message": "Profile picture exceeds the configured size limit"},
                    )
                digest.update(chunk)
                await run_in_threadpool(destination.write, chunk)
        if file_size == 0:
            raise HTTPException(
                status_code=400,
                detail={"code": "EMPTY_PROFILE_PICTURE", "message": "Empty images cannot be uploaded"},
            )
        await run_in_threadpool(validate_file_signature, path, suffix)

        now = datetime.now(timezone.utc)
        picture = ProfilePicture(
            user_id=user.id,
            original_filename=original_name,
            stored_filename=stored_name,
            file_size=file_size,
            mime_type=CANONICAL_MIME_TYPES[suffix],
            checksum=digest.hexdigest(),
            created_at=now,
        )
        db.add(picture)
        await db.flush()
        picture_id = picture.id
        profile_url = f"/api/users/{user.id}/avatar/{picture_id}"

        user.profile_picture = profile_url
        user.profile_picture_id = picture_id
        user.profile_picture_updated_at = now
        user.updated_at = now
        await db.commit()
        await db.refresh(user)
        committed = True

        if previous_picture_id and previous_picture_id != picture_id:
            await delete_profile_picture_record(db, previous_picture_id)
        await publish_profile_update(user)
        return public_user(user, include_email=True)
    finally:
        await file.close()
        if not committed:
            await db.rollback()
            if path.exists():
                await run_in_threadpool(path.unlink)


@router.delete("/me/profile-picture", summary="Remove my profile picture")
async def remove_profile_picture(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    previous_picture_id = user.profile_picture_id
    now = datetime.now(timezone.utc)
    user.profile_picture = None
    user.profile_picture_id = None
    user.profile_picture_updated_at = None
    user.updated_at = now
    await db.commit()
    await db.refresh(user)
    if previous_picture_id:
        await delete_profile_picture_record(db, previous_picture_id)
    await publish_profile_update(user)
    return public_user(user, include_email=True)


@router.get("/{user_id}/avatar/{picture_id}", summary="Get a versioned profile picture")
async def get_profile_picture(
    user_id: str,
    picture_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owner_id = parse_uuid(user_id, "user_id")
    picture_uuid = parse_uuid(picture_id, "profile_picture_id")
    owner = (await db.execute(select(User).where(User.id == owner_id))).scalar_one_or_none()
    if not owner or owner.profile_picture_id != picture_uuid:
        raise HTTPException(status_code=404, detail={"code": "PROFILE_PICTURE_NOT_FOUND", "message": "Profile picture not found"})
    if not await can_view_field(db, owner, user.id, getattr(owner, "profile_picture_visibility", "everyone")):
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Profile picture is private"})
    picture = (
        await db.execute(select(ProfilePicture).where(ProfilePicture.id == picture_uuid, ProfilePicture.user_id == owner_id))
    ).scalar_one_or_none()
    if not picture:
        raise HTTPException(status_code=404, detail={"code": "PROFILE_PICTURE_NOT_FOUND", "message": "Profile picture not found"})
    path = safe_stored_path({"stored_filename": picture.stored_filename})
    if not path.is_file():
        raise HTTPException(status_code=404, detail={"code": "PROFILE_PICTURE_FILE_NOT_FOUND", "message": "Profile picture file is unavailable"})
    return FileResponse(path, media_type=picture.mime_type, headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.get("/{user_id}", summary="Get user details")
async def get_user(
    user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target_id = parse_uuid(user_id, "user_id")
    found = (await db.execute(select(User).where(User.id == target_id))).scalar_one_or_none()
    if not found:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "User not found"})
    return await public_user_for_viewer(db, found, user.id)


@router.put("/me", summary="Update my profile")
async def update_profile(
    payload: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    if "email" in changes and changes["email"] is not None:
        normalized_email = str(changes["email"]).lower()
        duplicate = (
            await db.execute(
                select(User).where(func.lower(User.email) == normalized_email, User.id != user.id)
            )
        ).scalar_one_or_none()
        if duplicate:
            raise HTTPException(status_code=400, detail={"code": "DUPLICATE_EMAIL", "message": "Email is already in use"})
        user.email = normalized_email
    if "username" in changes and changes["username"] is not None:
        normalized_username = changes["username"].strip()
        duplicate_username = (
            await db.execute(
                select(User).where(func.lower(User.username) == normalized_username.lower(), User.id != user.id)
            )
        ).scalar_one_or_none()
        if duplicate_username:
            raise HTTPException(status_code=400, detail={"code": "DUPLICATE_USERNAME", "message": "Username is already taken"})
        user.username = normalized_username
    if "full_name" in changes and changes["full_name"] is not None:
        user.full_name = changes["full_name"].strip()
    if "about" in changes:
        user.about = (changes["about"] or "").strip() or None
    if not changes:
        return public_user(user, include_email=True)
    user.updated_at = datetime.now(timezone.utc)
    await record_security_activity(
        db,
        user.id,
        "profile.updated",
        "Updated profile information",
        metadata={"fields": list(changes.keys())},
    )
    await db.commit()
    await db.refresh(user)
    await publish_profile_update(user)
    return public_user(user, include_email=True)


@router.get("/me/privacy", summary="Get my privacy settings")
async def get_privacy_settings(user: User = Depends(get_current_user)):
    return {
        "last_seen_visibility": user.last_seen_visibility,
        "online_status_visibility": user.online_status_visibility,
        "profile_picture_visibility": user.profile_picture_visibility,
        "read_receipts_enabled": bool(user.read_receipts_enabled),
    }


@router.put("/me/privacy", summary="Update my privacy settings")
async def update_privacy_settings(
    payload: PrivacySettingsUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    if "last_seen_visibility" in changes and changes["last_seen_visibility"] is not None:
        user.last_seen_visibility = changes["last_seen_visibility"]
    if "online_status_visibility" in changes and changes["online_status_visibility"] is not None:
        user.online_status_visibility = changes["online_status_visibility"]
    if "profile_picture_visibility" in changes and changes["profile_picture_visibility"] is not None:
        user.profile_picture_visibility = changes["profile_picture_visibility"]
    if "read_receipts_enabled" in changes and changes["read_receipts_enabled"] is not None:
        user.read_receipts_enabled = bool(changes["read_receipts_enabled"])
    user.updated_at = datetime.now(timezone.utc)
    await record_security_activity(
        db,
        user.id,
        "privacy.settings.updated",
        "Updated account privacy visibility settings",
        metadata=changes,
    )
    await db.commit()
    await db.refresh(user)
    return {
        "last_seen_visibility": user.last_seen_visibility,
        "online_status_visibility": user.online_status_visibility,
        "profile_picture_visibility": user.profile_picture_visibility,
        "read_receipts_enabled": bool(user.read_receipts_enabled),
    }


@router.put("/me/password", summary="Change password")
async def change_password(
    payload: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PASSWORD", "message": "Current password is incorrect"})
    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(payload.new_password)
    user.updated_at = now
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()
    return {"message": "Password changed successfully"}


@router.delete("/me", summary="Delete account")
async def delete_account(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(User).where(User.id == user.id))
    await db.commit()
    return {"message": "Account deleted successfully"}


@router.get("/me/recovery-codes/status", summary="Get remaining unused backup recovery codes count")
async def recovery_codes_status(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AccountRecoveryCode).where(
                AccountRecoveryCode.user_id == user.id,
                AccountRecoveryCode.used_at.is_(None),
            )
        )
    ).scalars().all()
    return {"remaining_count": len(rows)}


@router.post("/me/recovery-codes/regenerate", summary="Generate new one-time backup recovery codes")
async def regenerate_recovery_codes(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(AccountRecoveryCode).where(AccountRecoveryCode.user_id == user.id))
    now = datetime.now(timezone.utc)
    codes = []
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(8):
        part1 = "".join(secrets.choice(alphabet) for _ in range(4))
        part2 = "".join(secrets.choice(alphabet) for _ in range(4))
        code = f"{part1}-{part2}"
        codes.append(code)
        code_hash = hashlib.sha256(f"{user.id}:{code}".encode("utf-8")).hexdigest()
        db.add(AccountRecoveryCode(user_id=user.id, code_hash=code_hash, created_at=now))
    await db.commit()
    return {
        "codes": codes,
        "remaining_count": len(codes),
        "message": "Save these recovery codes in a safe place. Each code can only be used once.",
    }


@router.get("/me/sessions", summary="List active sessions for the current user")
async def get_my_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(RefreshToken)
            .where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > now,
            )
            .order_by(RefreshToken.last_used_at.desc(), RefreshToken.created_at.desc())
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": row.id,
                "user_agent": row.user_agent or "Unknown device",
                "ip_address": row.ip_address or "Unknown",
                "created_at": row.created_at,
                "last_used_at": row.last_used_at or row.created_at,
                "expires_at": row.expires_at,
            }
            for row in rows
        ]
    }


@router.delete("/me/sessions/{session_id}", summary="Revoke a specific session")
async def revoke_my_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sid = parse_uuid(session_id, "session_id")
    row = (
        await db.execute(select(RefreshToken).where(RefreshToken.id == sid, RefreshToken.user_id == user.id))
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail={"code": "SESSION_NOT_FOUND", "message": "Session not found"})
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        await record_security_activity(
            db,
            user.id,
            "session.revoked",
            "Revoked an active login session",
            metadata={"session_id": sid},
        )
        await db.commit()
    return {"message": "Session revoked", "session_id": sid}


@router.delete("/me/sessions", summary="Revoke all active sessions")
async def revoke_all_my_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await revoke_all_user_refresh_tokens(db, user.id)
    await record_security_activity(
        db,
        user.id,
        "session.revoked_all",
        "Signed out of all active sessions",
    )
    await db.commit()
    return {"message": "All sessions signed out"}


@router.get("/me/security", summary="Get aggregated Personal Privacy & Security Dashboard")
async def get_security_dashboard(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    sessions = (await get_my_sessions(user, db))["items"]

    blocks = (
        await db.execute(select(BlockedUser).where(BlockedUser.blocker_id == user.id))
    ).scalars().all()
    blocked_ids = [b.blocked_id for b in blocks]
    blocked_users_map: dict[str, User] = {}
    if blocked_ids:
        for bu in (await db.execute(select(User).where(User.id.in_(blocked_ids)))).scalars().all():
            blocked_users_map[bu.id] = bu

    att_rows = (
        await db.execute(
            select(Attachment, AttachmentAccess)
            .outerjoin(AttachmentAccess, AttachmentAccess.attachment_id == Attachment.id)
            .where(Attachment.sender_id == user.id, Attachment.deleted_at.is_(None))
            .order_by(Attachment.uploaded_at.desc())
            .limit(20)
        )
    ).all()

    activities = (
        await db.execute(
            select(SecurityActivity)
            .where(SecurityActivity.user_id == user.id)
            .order_by(SecurityActivity.created_at.desc())
            .limit(25)
        )
    ).scalars().all()

    return {
        "privacy": {
            "last_seen_visibility": user.last_seen_visibility,
            "online_status_visibility": user.online_status_visibility,
            "profile_picture_visibility": user.profile_picture_visibility,
            "read_receipts_enabled": bool(user.read_receipts_enabled),
        },
        "sessions": sessions,
        "blocked_users": [
            {
                "id": b.id,
                "blocked_id": b.blocked_id,
                "username": blocked_users_map[b.blocked_id].username if b.blocked_id in blocked_users_map else "unknown",
                "full_name": blocked_users_map[b.blocked_id].full_name if b.blocked_id in blocked_users_map else "User",
                "created_at": b.created_at,
            }
            for b in blocks
        ],
        "attachment_grants": [
            {
                "attachment_id": att.id,
                "original_filename": att.original_filename,
                "conversation_id": att.conversation_id,
                "uploaded_at": att.uploaded_at,
                "revoked": bool(acc and acc.revoked_at is not None),
                "revoked_at": acc.revoked_at if acc else None,
            }
            for att, acc in att_rows
        ],
        "recent_activity": [
            {
                "id": act.id,
                "event_type": act.event_type,
                "description": act.description,
                "ip_address": act.ip_address,
                "created_at": act.created_at,
            }
            for act in activities
        ],
        "generated_at": now,
    }
