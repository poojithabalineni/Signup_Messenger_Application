from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Conversation, User
from app.schemas import GroupCreate, GroupUpdate, MemberRequest
from app.security import get_current_user
from app.utils import parse_uuid

router = APIRouter(prefix="/api/groups", tags=["GROUPS"])


async def get_group(db: AsyncSession, group_id: str, user: User) -> Conversation:
    parsed_id = parse_uuid(group_id, "group_id")
    group = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == parsed_id,
                Conversation.conversation_type == "group",
            )
        )
    ).scalar_one_or_none()
    if not group:
        raise HTTPException(status_code=404, detail={"code": "GROUP_NOT_FOUND", "message": "Group not found"})
    if user.id not in {str(item) for item in (group.participants or [])}:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "You are not a member of this group"})
    return group


def _group_dict(group: Conversation, participant_details: Optional[list[dict]] = None) -> dict:
    data = {
        "id": group.id,
        "conversation_type": group.conversation_type,
        "participants": list(group.participants or []),
        "group_name": group.group_name,
        "description": group.description,
        "administrators": list(group.administrators or []),
        "archived_by": list(group.archived_by or []),
        "hidden_by": list(group.hidden_by or []),
        "created_at": group.created_at,
        "updated_at": group.updated_at,
    }
    if participant_details is not None:
        data["participant_details"] = participant_details
    return data


@router.post("/", status_code=201, summary="Create a group")
async def create_group(
    payload: GroupCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    members = {parse_uuid(x, "member_id") for x in payload.member_ids}
    members.add(user.id)
    valid_count = (
        await db.execute(select(func.count()).select_from(User).where(User.id.in_(list(members))))
    ).scalar_one()
    if valid_count != len(members):
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_MEMBER", "message": "One or more member identifiers are invalid"},
        )
    now = datetime.now(timezone.utc)
    group = Conversation(
        conversation_type="group",
        participants=sorted(members),
        group_name=payload.group_name,
        description=payload.description,
        administrators=[user.id],
        archived_by=[],
        hidden_by=[],
        created_at=now,
        updated_at=now,
    )
    db.add(group)
    await db.commit()
    await db.refresh(group)
    return _group_dict(group)


@router.get("/", summary="List my groups")
async def list_groups(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    all_groups = (
        await db.execute(select(Conversation).where(Conversation.conversation_type == "group"))
    ).scalars().all()
    my_groups = [g for g in all_groups if user.id in {str(x) for x in (g.participants or [])}]

    items = []
    for group in my_groups:
        member_ids = list(group.participants or [])
        members = (
            await db.execute(select(User).where(User.id.in_(member_ids)))
        ).scalars().all() if member_ids else []
        details = [
            {
                "id": m.id,
                "full_name": m.full_name or m.username or "Unavailable user",
                "username": m.username or "",
                "profile_picture": m.profile_picture,
            }
            for m in members
        ]
        items.append(_group_dict(group, details))
    return {"items": items}


@router.get("/{group_id}", summary="Get group details")
async def group_details(
    group_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    group = await get_group(db, group_id, user)
    member_ids = list(group.participants or [])
    members = (
        await db.execute(select(User).where(User.id.in_(member_ids)))
    ).scalars().all() if member_ids else []
    details = [
        {
            "id": m.id,
            "full_name": m.full_name or m.username or "Unavailable user",
            "username": m.username or "",
            "profile_picture": m.profile_picture,
        }
        for m in members
    ]
    return _group_dict(group, details)


@router.put("/{group_id}", summary="Update group")
async def update_group(
    group_id: str,
    payload: GroupUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    group = await get_group(db, group_id, user)
    if user.id not in (group.administrators or []):
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Only group administrators can update this group"},
        )
    changes = payload.model_dump(exclude_unset=True)
    if "group_name" in changes:
        group.group_name = changes["group_name"]
    if "description" in changes:
        group.description = changes["description"]
    group.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {"message": "Group updated successfully", "group_id": group_id}


@router.post("/{group_id}/members", summary="Add a group member")
async def add_member(
    group_id: str,
    payload: MemberRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    group = await get_group(db, group_id, user)
    if user.id not in (group.administrators or []):
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Only group administrators can add members"},
        )
    member_id = parse_uuid(payload.user_id, "user_id")
    if not (await db.execute(select(User).where(User.id == member_id))).scalar_one_or_none():
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "User not found"})
    participants = list(group.participants or [])
    if member_id not in participants:
        group.participants = [*participants, member_id]
        group.updated_at = datetime.now(timezone.utc)
        await db.commit()
    return {"message": "Member added", "group_id": group_id, "user_id": payload.user_id}


@router.delete("/{group_id}/members/{user_id}", summary="Remove a group member")
async def remove_member(
    group_id: str,
    user_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    group = await get_group(db, group_id, user)
    if user.id not in (group.administrators or []):
        raise HTTPException(
            status_code=403,
            detail={"code": "FORBIDDEN", "message": "Only group administrators can remove members"},
        )
    target_id = parse_uuid(user_id, "user_id")
    group.participants = [x for x in (group.participants or []) if x != target_id]
    group.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {"message": "Member removed", "group_id": group_id, "user_id": user_id}


@router.post("/{group_id}/leave", summary="Leave a group")
async def leave_group(
    group_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    group = await get_group(db, group_id, user)
    group.participants = [x for x in (group.participants or []) if x != user.id]
    group.administrators = [x for x in (group.administrators or []) if x != user.id]
    group.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {"message": "You left the group", "group_id": group_id}
