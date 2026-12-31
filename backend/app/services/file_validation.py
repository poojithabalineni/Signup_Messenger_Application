"""Centralized strict file validation service rejecting executables, scripts, and disguised binaries."""

import mimetypes
import re
from pathlib import Path
from typing import Optional

from fastapi import HTTPException

# Explicitly blocked executable, installer, script, and system binary extensions.
BLOCKED_EXTENSIONS = {
    ".exe", ".dll", ".bat", ".cmd", ".msi", ".msp", ".sh", ".bash", ".zsh", ".app",
    ".com", ".scr", ".pif", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".ps1",
    ".psm1", ".py", ".pyc", ".php", ".pl", ".rb", ".jar", ".class", ".apk", ".ipa",
    ".dmg", ".pkg", ".iso", ".img", ".bin", ".elf", ".so", ".dylib", ".deb", ".rpm",
    ".hta", ".cpl", ".reg", ".gadget", ".lnk", ".svg", ".html", ".htm", ".xhtml",
}

# Known executable magic byte headers to catch renamed binaries even with harmless extensions.
EXECUTABLE_SIGNATURES = (
    b"MZ",                      # Windows PE / DOS EXE / DLL
    b"\x7fELF",                 # Linux ELF binary
    b"\xfe\xed\xfa\xce",        # macOS Mach-O 32-bit BE
    b"\xfe\xed\xfa\xcf",        # macOS Mach-O 64-bit BE
    b"\xce\xfa\xed\xfe",        # macOS Mach-O 32-bit LE
    b"\xcf\xfa\xed\xfe",        # macOS Mach-O 64-bit LE
    b"\xca\xfe\xba\xbe",        # macOS Universal / Java class
    b"#!",                      # Shell / script shebang
)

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
GENERIC_MIME_TYPES = {"application/octet-stream", "binary/octet-stream"}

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


def sanitize_filename(raw_name: Optional[str], default: str = "attachment") -> str:
    """Strip path traversal components, null bytes, and control characters."""
    name = (raw_name or default).replace("\\", "/").replace("\x00", "")
    base = Path(name).name.strip()
    base = re.sub(r"[\x00-\x1f\x7f]", "", base)
    if not base or base in (".", ".."):
        base = default
    return base[:200]


def validate_upload_metadata(filename: str, content_type: Optional[str], is_voice: bool = False) -> tuple[str, str]:
    """Validate extension, double extensions, blocked binaries, and MIME type."""
    lower_name = filename.lower()
    suffix = Path(lower_name).suffix

    if suffix in BLOCKED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "BLOCKED_FILE_TYPE",
                "message": f"Executable and script files ({suffix}) are not allowed for security reasons.",
            },
        )

    # Reject disguised double extensions such as invoice.exe.pdf
    parts = [p for p in lower_name.split(".") if p]
    if len(parts) > 2:
        for mid in parts[1:-1]:
            if f".{mid}" in BLOCKED_EXTENSIONS:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "SUSPICIOUS_DOUBLE_EXTENSION",
                        "message": "Files containing executable extensions inside the filename are not allowed.",
                    },
                )

    expected_mimes = ALLOWED_FILE_TYPES.get(suffix)
    if not expected_mimes or (is_voice and suffix not in VOICE_EXTENSIONS):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "UNSUPPORTED_FILE",
                "message": "Unsupported audio format for voice message." if is_voice else f"File type '{suffix or 'unknown'}' is not supported.",
            },
        )

    raw_mime = (content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream").lower()
    mime_type = raw_mime.split(";")[0].strip()
    if mime_type not in expected_mimes and mime_type not in GENERIC_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "MIME_TYPE_MISMATCH",
                "message": "File MIME type does not match its extension.",
            },
        )

    canonical_mime = "audio/webm" if (is_voice and suffix == ".webm") else CANONICAL_MIME_TYPES[suffix]
    return suffix, canonical_mime


def validate_file_bytes_signature(header: bytes, suffix: str) -> None:
    """Reject disguised executables and verify magic-byte signature matches the extension."""
    for sig in EXECUTABLE_SIGNATURES:
        if header.startswith(sig):
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "EXECUTABLE_CONTENT_DETECTED",
                    "message": "This file appears to contain executable code and has been blocked.",
                },
            )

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
            detail={
                "code": "INVALID_FILE_CONTENT",
                "message": "File content does not match the selected file extension.",
            },
        )
