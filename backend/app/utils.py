import uuid
from fastapi import HTTPException


def parse_uuid(value: str, name: str = "id") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except Exception:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_ID", "message": f"{name} is not a valid identifier"},
        )


def public_user(user, include_email: bool = False) -> dict:
    if isinstance(user, dict):
        result = {
            "id": str(user["id"]),
            "first_name": user.get("first_name"),
            "last_name": user.get("last_name"),
            "full_name": user.get("full_name") or user.get("username") or "Unavailable user",
            "username": user.get("username") or "",
            "profile_picture": user.get("profile_picture"),
            "status": user.get("status", "offline"),
            "last_seen": user.get("last_seen"),
        }
        if include_email:
            result["email"] = user.get("email")
        return result

    result = {
        "id": str(user.id),
        "first_name": user.first_name,
        "last_name": user.last_name,
        "full_name": user.full_name or user.username or "Unavailable user",
        "username": user.username or "",
        "profile_picture": user.profile_picture,
        "status": user.status or "offline",
        "last_seen": user.last_seen,
    }
    if include_email:
        result["email"] = user.email
    return result
