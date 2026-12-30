import uuid
from fastapi import HTTPException


def parse_uuid(value: str, name: str = "id") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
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
            "about": user.get("about"),
            "status": user.get("status", "offline"),
            "last_seen": user.get("last_seen"),
            "created_at": user.get("created_at"),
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
        "about": getattr(user, "about", None),
        "status": user.status or "offline",
        "last_seen": user.last_seen,
        "created_at": getattr(user, "created_at", None),
    }
    if include_email:
        result["email"] = user.email
    return result


async def can_view_field(db, target_user, viewer_id: str, visibility: str) -> bool:
    """Return True if viewer_id is allowed to see a field with the given visibility rule."""
    if not target_user or str(target_user.id) == str(viewer_id):
        return True
    if visibility == "nobody":
        return False
    if visibility == "contacts":
        from sqlalchemy import select
        from app.models import Contact

        is_contact = (
            await db.execute(
                select(Contact.id).where(
                    Contact.owner_id == str(target_user.id),
                    Contact.contact_id == str(viewer_id),
                ).limit(1)
            )
        ).scalar_one_or_none()
        return is_contact is not None
    return True


async def public_user_for_viewer(db, target_user, viewer_id: str, include_email: bool = False) -> dict:
    """Serialize a user while enforcing their backend privacy visibility settings."""
    data = public_user(target_user, include_email=include_email)
    if not target_user or str(target_user.id) == str(viewer_id):
        return data

    if not await can_view_field(db, target_user, viewer_id, getattr(target_user, "profile_picture_visibility", "everyone")):
        data["profile_picture"] = None
    if not await can_view_field(db, target_user, viewer_id, getattr(target_user, "online_status_visibility", "everyone")):
        data["status"] = "offline"
    if not await can_view_field(db, target_user, viewer_id, getattr(target_user, "last_seen_visibility", "everyone")):
        data["last_seen"] = None
    return data
