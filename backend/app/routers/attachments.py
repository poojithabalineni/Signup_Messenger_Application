import hashlib
import logging
import mimetypes
import secrets
from datetime import datetime, timezone
from pathlib import Path

from typing import Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.exceptions import AttachmentUploadError
from app.models import Attachment, Message, User
from app.routers.auth import _client_ip, _enforce_rate_limit
from app.routers.blocks import ensure_not_blocked_in_conversation
from app.routers.conversations import is_member
from app.routers.messages import create_message
from app.security import get_current_user
from app.utils import parse_uuid, public_user
from app.websocket_manager import manager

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
    if suffix in {".jpg", ".jpeg"}:
        valid = header.startswith(b"\xff\xd8\xff")
    elif suffix == ".png":
        valid = header.startswith(b"\x89PNG\r\n\x1a\n")
    elif suffix == ".gif":
        valid = header.startswith((b"GIF87a", b"GIF89a"))
    elif suffix == ".webp":
        valid = header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    elif suffix == ".pdf":
        valid = header.startswith(b"%PDF-")
    elif suffix in {".zip", ".docx", ".xlsx", ".pptx"}:
        valid = header.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"))
    elif suffix in {".doc", ".xls", ".ppt"}:
        valid = header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    elif suffix in {".mp4", ".mov", ".m4a"}:
        valid = len(header) >= 12 and header[4:8] == b"ftyp"
    elif suffix == ".webm":
        valid = header.startswith(b"\x1a\x45\xdf\xa3")
    elif suffix in {".ogg", ".opus"}:
        valid = header.startswith(b"OggS")
    elif suffix == ".wav":
        valid = header.startswith(b"RIFF") and header[8:12] == b"WAVE"
    elif suffix == ".mp3":
        valid = header.startswith(b"ID3") or (len(header) > 1 and header[0] == 0xFF and header[1] & 0xE0 == 0xE0)
    elif suffix in {".txt", ".csv"}:
        valid = b"\x00" not in header
        if valid:
            try:
                header.decode("utf-8")
            except UnicodeDecodeError:
                valid = False
    else:
        valid = False
    if not valid:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_FILE_CONTENT", "message": "File content does not match the selected file type"},
        )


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
) -> dict:
    conversation = await is_member(db, conversation_id, user)
    await ensure_not_blocked_in_conversation(db, conversation, user.id)
    original_name = Path((file.filename or ("voice-message.webm" if is_voice else "attachment")).replace("\\", "/")).name
    suffix = Path(original_name).suffix.lower()
    expected_mimes = ALLOWED_FILE_TYPES.get(suffix)
    if not expected_mimes or (is_voice and suffix not in VOICE_EXTENSIONS):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "UNSUPPORTED_FILE",
                "message": "Unsupported audio format for voice message" if is_voice else "This file extension is not allowed",
            },
        )
    raw_mime = (file.content_type or mimetypes.guess_type(original_name)[0] or "application/octet-stream").lower()
    mime_type = raw_mime.split(";")[0].strip()
    if mime_type not in expected_mimes and mime_type not in GENERIC_MIME_TYPES:
        raise HTTPException(status_code=400, detail={"code": "MIME_TYPE_MISMATCH", "message": "File content type does not match its extension"})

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


@router.post("/upload", status_code=201, summary="Upload an attachment")
async def upload_attachment(
    conversation_id: str = Form(...),
    file: UploadFile = File(...),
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
    return await store_attachment(db, conversation_id, file, user)


@router.post("/voice", status_code=201, summary="Upload a voice message")
async def upload_voice_message(
    conversation_id: str = Form(...),
    duration_seconds: Optional[float] = Form(default=None),
    file: UploadFile = File(...),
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
    return await store_attachment(db, conversation_id, file, user, is_voice=True, duration_seconds=duration_seconds)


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
    return await attachment_response(db, attachment)


@router.get("/{attachment_id}/download", summary="Download an attachment")
async def download_attachment(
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
    path = safe_stored_path(attachment)
    if not path.is_file():
        raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND", "message": "Stored file is unavailable"})
    return FileResponse(
        path,
        filename=attachment.original_filename,
        media_type=attachment.mime_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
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
