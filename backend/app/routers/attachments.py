import hashlib
import logging
import mimetypes
import secrets
from datetime import datetime, timezone
from pathlib import Path

from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.exceptions import AttachmentUploadError
from app.models import Attachment, AttachmentAccess, Message, User, VoiceTranscript
from app.routers.auth import _client_ip, _enforce_rate_limit
from app.routers.blocks import ensure_not_blocked_in_conversation
from app.routers.conversations import is_member
from app.routers.messages import create_message
from app.schemas import MessagePermissionPolicy
from app.security import decode_access_token, get_current_user
from app.services.file_validation import (
    ALLOWED_FILE_TYPES,
    CANONICAL_MIME_TYPES,
    GENERIC_MIME_TYPES,
    VOICE_EXTENSIONS,
    sanitize_filename,
    validate_file_bytes_signature,
    validate_upload_metadata,
)
from app.services.security_service import (
    create_signed_attachment_token,
    ensure_attachment_accessible,
    get_attachment_access_record,
    record_security_activity,
    verify_signed_attachment_token,
)
from app.utils import parse_uuid, public_user
from app.websocket_manager import manager

optional_bearer = HTTPBearer(auto_error=False)


async def optional_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_bearer),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    if not credentials:
        return None
    user_id = decode_access_token(credentials.credentials)
    return (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()

router = APIRouter(prefix="/api/attachments", tags=["ATTACHMENTS"])
message_attachments_router = APIRouter(prefix="/api/messages", tags=["ATTACHMENTS"])
logger = logging.getLogger(__name__)

ALLOWED_FILE_TYPES = {
    ".jpg": {"image/jpeg", "image/jpg"},
    ".jpeg": {"image/jpeg", "image/jpg"},
    ".png": {"image/png"},
    ".gif": {"image/gif"},
    ".webp": {"image/webp"},
    ".pdf": {"application/pdf"},
    ".doc": {"application/msword", "application/vnd.ms-word"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    ".txt": {"text/plain"},
    ".xls": {"application/vnd.ms-excel", "application/excel"},
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    ".csv": {"text/csv", "application/csv", "application/vnd.ms-excel"},
    ".ppt": {"application/vnd.ms-powerpoint", "application/mspowerpoint"},
    ".pptx": {"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
    ".zip": {"application/zip", "application/x-zip-compressed"},
    ".mp4": {"video/mp4"},
    ".mov": {"video/quicktime"},
    ".webm": {"video/webm", "audio/webm"},
    ".ogg": {"audio/ogg", "application/ogg"},
    ".opus": {"audio/opus", "audio/ogg"},
    ".mp3": {"audio/mpeg", "audio/mp3"},
    ".wav": {"audio/wav", "audio/x-wav"},
    ".m4a": {"audio/mp4", "audio/x-m4a", "video/mp4"},
}
VOICE_EXTENSIONS = {".webm", ".ogg", ".opus", ".mp3", ".wav", ".m4a"}
CANONICAL_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".zip": "application/zip",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
}
GENERIC_MIME_TYPES = {"application/octet-stream", "binary/octet-stream"}


def validate_file_signature(path: Path, suffix: str) -> None:
    with path.open("rb") as source:
        header = source.read(32)
    validate_file_bytes_signature(header, suffix)


def safe_stored_path(attachment) -> Path:
    storage_root = settings.upload_dir.resolve()
    stored_filename = attachment.get("stored_filename") if isinstance(attachment, dict) else attachment.stored_filename
    if stored_filename:
        if Path(stored_filename).name != stored_filename:
            raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND", "message": "Stored file is unavailable"})
        path = (storage_root / stored_filename).resolve()
    else:
        raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND", "message": "Stored file is unavailable"})
    if path == storage_root or storage_root not in path.parents:
        raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND", "message": "Stored file is unavailable"})
    return path


async def store_attachment(
    db: AsyncSession,
    conversation_id: str,
    file: UploadFile,
    user: User,
    is_voice: bool = False,
    duration_seconds: Optional[float] = None,
    permissions: Optional[MessagePermissionPolicy] = None,
) -> dict:
    conversation = await is_member(db, conversation_id, user)
    await ensure_not_blocked_in_conversation(db, conversation, user.id)
    original_name = sanitize_filename(file.filename, "voice-message.webm" if is_voice else "attachment")
    suffix, canonical_mime = validate_upload_metadata(original_name, file.content_type, is_voice=is_voice)

    if duration_seconds is not None and (duration_seconds < 0 or duration_seconds > 3600):
        raise HTTPException(status_code=400, detail={"code": "INVALID_DURATION", "message": "Voice duration must be between 0 and 3600 seconds"})

    used_bytes = (
        await db.execute(
            select(func.coalesce(func.sum(Attachment.file_size), 0)).where(
                Attachment.sender_id == user.id,
                Attachment.deleted_at.is_(None),
            )
        )
    ).scalar_one()
    if used_bytes >= settings.user_storage_quota_bytes:
        raise HTTPException(
            status_code=413,
            detail={"code": "STORAGE_QUOTA_EXCEEDED", "message": "Your storage quota has been reached. Delete old files to upload more."},
        )

    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{secrets.token_hex(16)}{suffix}"
    path = settings.upload_dir.resolve() / stored_name
    digest = hashlib.sha256()
    file_size = 0
    max_size = settings.max_voice_size if is_voice else settings.max_upload_size
    try:
        with path.open("xb") as destination:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                file_size += len(chunk)
                if file_size > max_size:
                    raise HTTPException(
                        status_code=413,
                        detail={"code": "FILE_TOO_LARGE", "message": "File exceeds the configured upload limit"},
                    )
                if used_bytes + file_size > settings.user_storage_quota_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail={"code": "STORAGE_QUOTA_EXCEEDED", "message": "File would exceed your storage quota"},
                    )
                digest.update(chunk)
                destination.write(chunk)
        if file_size == 0:
            raise HTTPException(status_code=400, detail={"code": "EMPTY_FILE", "message": "Empty files cannot be uploaded"})
        validate_file_signature(path, suffix)
        canonical_mime = "audio/webm" if (is_voice and suffix == ".webm") else CANONICAL_MIME_TYPES[suffix]
        now = datetime.now(timezone.utc)
        att = Attachment(
            sender_id=user.id,
            conversation_id=conversation.id,
            original_filename=original_name,
            stored_filename=stored_name,
            file_size=file_size,
            mime_type=canonical_mime,
            checksum=digest.hexdigest(),
            is_voice_message=is_voice,
            duration_seconds=round(float(duration_seconds), 2) if duration_seconds is not None else None,
            uploaded_at=now,
        )
        db.add(att)
        await db.flush()
        db.add(
            AttachmentAccess(
                attachment_id=att.id,
                policy={"private": True, "revocable": True},
                created_at=now,
            )
        )
        await db.commit()
        await db.refresh(att)
        try:
            message = await create_message(
                db,
                conversation,
                user,
                None,
                "voice" if is_voice else "attachment",
                att.id,
                permissions=permissions,
            )
        except Exception:
            await db.execute(delete(Attachment).where(Attachment.id == att.id))
            await db.commit()
            raise
        return {
            "id": att.id,
            "original_filename": original_name,
            "file_size": file_size,
            "mime_type": att.mime_type,
            "checksum": att.checksum,
            "is_voice_message": att.is_voice_message,
            "duration_seconds": att.duration_seconds,
            "upload_status": "completed",
            "message": message,
        }
    except HTTPException:
        if path.exists():
            path.unlink()
        raise
    except OSError as exc:
        logger.exception("File storage I/O error in conversation %s", conversation.id)
        if path.exists():
            path.unlink()
        raise AttachmentUploadError(
            message="File storage is temporarily unavailable.",
            code="STORAGE_ERROR",
            status_code=500,
        ) from exc
    except SQLAlchemyError:
        await db.rollback()
        logger.exception("Database error while saving %s attachment in conversation %s", "voice" if is_voice else "file", conversation.id)
        if path.exists():
            path.unlink()
        raise
    finally:
        await file.close()


def _parse_bool_form(value: Optional[str], default: bool = True) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() not in ("false", "0", "no", "off")


@router.post("/upload", status_code=201, summary="Upload an attachment")
async def upload_attachment(
    conversation_id: str = Form(...),
    file: UploadFile = File(...),
    allow_forward: Optional[str] = Form(default=None),
    allow_save: Optional[str] = Form(default=None),
    allow_download: Optional[str] = Form(default=None),
    request: Request = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _enforce_rate_limit(
        db,
        f"upload_user:{user.id}:{_client_ip(request)}",
        max_attempts=30,
        window_seconds=60,
        code="UPLOAD_RATE_LIMITED",
        message="Too many file uploads. Please wait a moment before uploading again.",
    )
    perms = None
    if allow_forward is not None or allow_save is not None or allow_download is not None:
        perms = MessagePermissionPolicy(
            allow_forward=_parse_bool_form(allow_forward, True),
            allow_save=_parse_bool_form(allow_save, True),
            allow_download=_parse_bool_form(allow_download, True),
        )
    return await store_attachment(db, conversation_id, file, user, permissions=perms)


@router.post("/voice", status_code=201, summary="Upload a voice message")
async def upload_voice_message(
    conversation_id: str = Form(...),
    duration_seconds: Optional[float] = Form(default=None),
    file: UploadFile = File(...),
    allow_forward: Optional[str] = Form(default=None),
    allow_save: Optional[str] = Form(default=None),
    allow_download: Optional[str] = Form(default=None),
    request: Request = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _enforce_rate_limit(
        db,
        f"upload_user:{user.id}:{_client_ip(request)}",
        max_attempts=30,
        window_seconds=60,
        code="UPLOAD_RATE_LIMITED",
        message="Too many voice uploads. Please wait a moment before uploading again.",
    )
    perms = None
    if allow_forward is not None or allow_save is not None or allow_download is not None:
        perms = MessagePermissionPolicy(
            allow_forward=_parse_bool_form(allow_forward, True),
            allow_save=_parse_bool_form(allow_save, True),
            allow_download=_parse_bool_form(allow_download, True),
        )
    return await store_attachment(db, conversation_id, file, user, is_voice=True, duration_seconds=duration_seconds, permissions=perms)


@message_attachments_router.post("/voice", status_code=201, summary="Upload a voice message to a conversation")
async def upload_message_voice(
    conversation_id: str = Form(...),
    duration_seconds: Optional[float] = Form(default=None),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await store_attachment(db, conversation_id, file, user, is_voice=True, duration_seconds=duration_seconds)


@message_attachments_router.post("/upload", status_code=201, summary="Upload an attachment to a message")
async def upload_message_attachment(
    conversation_id: str = Form(...),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await store_attachment(db, conversation_id, file, user)


@message_attachments_router.post("/{conversation_id}/attachments", status_code=201, summary="Upload a conversation attachment")
async def upload_conversation_attachment(
    conversation_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await store_attachment(db, conversation_id, file, user)


async def attachment_response(db: AsyncSession, attachment: Attachment) -> dict:
    sender = (await db.execute(select(User).where(User.id == attachment.sender_id))).scalar_one_or_none()
    return {
        "id": attachment.id,
        "original_filename": attachment.original_filename,
        "file_size": attachment.file_size,
        "mime_type": attachment.mime_type,
        "checksum": attachment.checksum,
        "is_voice_message": bool(attachment.is_voice_message),
        "duration_seconds": attachment.duration_seconds,
        "sender": public_user(sender) if sender else None,
        "uploaded_at": attachment.uploaded_at,
        "download_url": f"/api/attachments/{attachment.id}/download",
    }


@message_attachments_router.get("/{conversation_id}/attachments", summary="List conversation attachments")
async def list_conversation_attachments(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(Attachment)
            .where(Attachment.conversation_id == conv.id, Attachment.deleted_at.is_(None))
            .order_by(Attachment.uploaded_at.desc())
        )
    ).scalars().all()
    visible = []
    for item in rows:
        linked = (
            await db.execute(select(Message).where(Message.attachment_id == item.id))
        ).scalars().all()
        if linked and all(m.expires_at is not None and m.expires_at <= now for m in linked):
            continue
        visible.append(await attachment_response(db, item))
    return {"items": visible}


async def _ensure_attachment_not_expired(db: AsyncSession, attachment_id: str) -> None:
    now = datetime.now(timezone.utc)
    linked = (
        await db.execute(select(Message).where(Message.attachment_id == attachment_id))
    ).scalars().all()
    if linked and all(m.expires_at is not None and m.expires_at <= now for m in linked):
        raise HTTPException(
            status_code=404,
            detail={"code": "ATTACHMENT_EXPIRED", "message": "This disappearing attachment has expired"},
        )


@router.get("/{attachment_id}", summary="Get attachment details")
async def attachment_details(
    attachment_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    att_uuid = parse_uuid(attachment_id, "attachment_id")
    attachment = (await db.execute(select(Attachment).where(Attachment.id == att_uuid))).scalar_one_or_none()
    if not attachment or attachment.deleted_at:
        raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
    await is_member(db, attachment.conversation_id, user)
    await _ensure_attachment_not_expired(db, attachment.id)
    await ensure_attachment_accessible(db, attachment, user.id)
    return await attachment_response(db, attachment)


@router.get("/{attachment_id}/access", summary="Issue a short-lived signed attachment access URL")
async def get_attachment_access_url(
    attachment_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    att_uuid = parse_uuid(attachment_id, "attachment_id")
    attachment = (await db.execute(select(Attachment).where(Attachment.id == att_uuid))).scalar_one_or_none()
    if not attachment or attachment.deleted_at:
        raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
    await is_member(db, attachment.conversation_id, user)
    await _ensure_attachment_not_expired(db, attachment.id)
    await ensure_attachment_accessible(db, attachment, user.id)

    token, expires_at = create_signed_attachment_token(attachment.id, user.id)
    return {
        "attachment_id": attachment.id,
        "revoked": False,
        "expires_at": expires_at,
        "access_url": f"/api/attachments/{attachment.id}/download?access_token={token}",
    }


@router.post("/{attachment_id}/revoke", summary="Revoke future access to an attachment")
async def revoke_attachment_access(
    attachment_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    att_uuid = parse_uuid(attachment_id, "attachment_id")
    attachment = (await db.execute(select(Attachment).where(Attachment.id == att_uuid))).scalar_one_or_none()
    if not attachment or attachment.deleted_at:
        raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
    conversation = await is_member(db, attachment.conversation_id, user)
    is_admin = user.id in {str(a) for a in (conversation.administrators or [])}
    if attachment.sender_id != user.id and not is_admin:
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Only the sender or a group administrator can revoke attachment access"},
        )

    now = datetime.now(timezone.utc)
    access = await get_attachment_access_record(db, attachment.id)
    if not access:
        access = AttachmentAccess(attachment_id=attachment.id, policy={"private": True}, created_at=now)
        db.add(access)
    access.revoked_at = now
    access.revoked_by = user.id

    await record_security_activity(
        db,
        user.id,
        "attachment.access.revoked",
        "Revoked future access to an attachment",
        metadata={"attachment_id": attachment.id, "conversation_id": attachment.conversation_id},
    )
    await db.commit()
    await manager.broadcast(
        attachment.conversation_id,
        {
            "event": "attachment.revoked",
            "data": {"attachment_id": attachment.id, "conversation_id": attachment.conversation_id, "revoked_at": now},
        },
    )
    return {"attachment_id": attachment.id, "revoked": True, "revoked_at": now}


@router.get("/{attachment_id}/download", summary="Download an attachment")
async def download_attachment(
    attachment_id: str,
    user: Optional[User] = Depends(optional_current_user),
    db: AsyncSession = Depends(get_db),
    access_token: Optional[str] = None,
):
    att_uuid = parse_uuid(attachment_id, "attachment_id")
    if access_token:
        user_id = verify_signed_attachment_token(access_token, att_uuid)
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail={"code": "NOT_AUTHENTICATED", "message": "Authentication required"})

    attachment = (await db.execute(select(Attachment).where(Attachment.id == att_uuid))).scalar_one_or_none()
    if not attachment or attachment.deleted_at:
        raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
    await is_member(db, attachment.conversation_id, user)
    await _ensure_attachment_not_expired(db, attachment.id)
    await ensure_attachment_accessible(db, attachment, user.id)
    path = safe_stored_path(attachment)
    if not path.is_file():
        raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND", "message": "Stored file is unavailable"})
    return FileResponse(
        path,
        filename=attachment.original_filename,
        media_type=attachment.mime_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )


@router.get("/{attachment_id}/preview", summary="Secure inline preview for in-app only / view-only attachments")
async def preview_attachment(
    attachment_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve inline preview to authenticated conversation members even when device download is disabled.

    Revoked, expired, or unauthorized attachments are strictly rejected.
    """
    att_uuid = parse_uuid(attachment_id, "attachment_id")
    attachment = (await db.execute(select(Attachment).where(Attachment.id == att_uuid))).scalar_one_or_none()
    if not attachment or attachment.deleted_at:
        raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
    await is_member(db, attachment.conversation_id, user)
    await _ensure_attachment_not_expired(db, attachment.id)
    access = (
        await db.execute(select(AttachmentAccess).where(AttachmentAccess.attachment_id == attachment.id))
    ).scalar_one_or_none()
    if access and access.revoked_at is not None:
        raise HTTPException(
            status_code=403,
            detail={"code": "ATTACHMENT_REVOKED", "message": "Access to this attachment has been revoked."},
        )
    path = safe_stored_path(attachment)
    if not path.is_file():
        raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND", "message": "Stored file is unavailable"})
    return FileResponse(
        path,
        media_type=attachment.mime_type,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.delete("/{attachment_id}", summary="Delete an attachment")
async def delete_attachment(
    attachment_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    att_uuid = parse_uuid(attachment_id, "attachment_id")
    attachment = (await db.execute(select(Attachment).where(Attachment.id == att_uuid))).scalar_one_or_none()
    if not attachment or attachment.deleted_at:
        raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
    if attachment.sender_id != user.id:
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Only the attachment sender can delete it"},
        )
    await is_member(db, attachment.conversation_id, user)
    path = safe_stored_path(attachment)
    now = datetime.now(timezone.utc)

    linked_messages = (
        await db.execute(select(Message).where(Message.attachment_id == attachment.id))
    ).scalars().all()
    for message in linked_messages:
        message.is_deleted = True
        message.is_deleted_for_everyone = True
        message.content = None
        message.attachment_id = None
        message.reactions = []
        message.deleted_at = now
        message.deleted_by = user.id
        message.updated_at = now

    await db.execute(delete(Attachment).where(Attachment.id == attachment.id))
    await db.commit()
    if path.is_file():
        path.unlink()
    for message in linked_messages:
        await manager.broadcast(
            message.conversation_id,
            {
                "event": "message.deleted",
                "data": {
                    "message_id": message.id,
                    "delete_type": "for_everyone",
                    "is_deleted_for_everyone": True,
                    "deleted_at": now,
                    "deleted_by": user.id,
                },
            },
        )
    return {"message": "Attachment deleted successfully"}


@router.get("/{attachment_id}/transcript", summary="VOICE-01: Get voice message transcript")
async def get_voice_transcript(
    attachment_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    att_uuid = parse_uuid(attachment_id, "attachment_id")
    attachment = (await db.execute(select(Attachment).where(Attachment.id == att_uuid))).scalar_one_or_none()
    if not attachment or attachment.deleted_at:
        raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
    if not attachment.is_voice_message:
        raise HTTPException(status_code=400, detail={"code": "NOT_A_VOICE_MESSAGE", "message": "Transcripts are available for voice messages only"})
    await is_member(db, attachment.conversation_id, user)
    await _ensure_attachment_not_expired(db, attachment.id)
    await ensure_attachment_accessible(db, attachment, user.id)

    tr = (await db.execute(select(VoiceTranscript).where(VoiceTranscript.attachment_id == attachment.id))).scalar_one_or_none()
    if not tr:
        return {
            "attachment_id": attachment.id,
            "status": "provider_unconfigured",
            "transcript_text": None,
            "language": None,
            "model_version": "none",
            "message": "No external speech-to-text provider is configured on the server.",
        }
    return {
        "attachment_id": attachment.id,
        "status": tr.status,
        "transcript_text": tr.transcript_text,
        "language": tr.language,
        "model_version": tr.model_version,
        "error_message": tr.error_message,
        "updated_at": tr.updated_at,
    }


@router.post("/{attachment_id}/transcription/retry", summary="VOICE-01: Queue or retry voice message transcription")
async def retry_voice_transcription(
    attachment_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    att_uuid = parse_uuid(attachment_id, "attachment_id")
    attachment = (await db.execute(select(Attachment).where(Attachment.id == att_uuid))).scalar_one_or_none()
    if not attachment or attachment.deleted_at:
        raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found"})
    if not attachment.is_voice_message:
        raise HTTPException(status_code=400, detail={"code": "NOT_A_VOICE_MESSAGE", "message": "Transcripts are available for voice messages only"})
    await is_member(db, attachment.conversation_id, user)
    await _ensure_attachment_not_expired(db, attachment.id)
    await ensure_attachment_accessible(db, attachment, user.id)

    now = datetime.now(timezone.utc)
    tr = (await db.execute(select(VoiceTranscript).where(VoiceTranscript.attachment_id == attachment.id))).scalar_one_or_none()
    if not tr:
        tr = VoiceTranscript(
            attachment_id=attachment.id,
            status="provider_unconfigured",
            model_version="none",
            error_message="Configure an STT provider to enable automatic transcription.",
            created_at=now,
            updated_at=now,
        )
        db.add(tr)
    else:
        tr.status = "provider_unconfigured"
        tr.error_message = "Configure an STT provider to enable automatic transcription."
        tr.updated_at = now
    await db.commit()
    await db.refresh(tr)
    return {
        "attachment_id": attachment.id,
        "status": tr.status,
        "transcript_text": tr.transcript_text,
        "error_message": tr.error_message,
        "updated_at": tr.updated_at,
    }
