"""AI-01, AI-02, AI-03, AI-05, AI-06: Consent-gated AI endpoints with safe fallbacks."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Conversation, ConversationSummary, Message, User, UserAISettings
from app.routers.conversations import is_member
from app.schemas import (
    AISettingsUpdate,
    AssistantQueryRequest,
    RewriteRequest,
    SemanticSearchRequest,
    SmartReplyRequest,
)
from app.security import get_current_user
from app.services.ai_provider import (
    build_catchup_summary,
    compute_similarity_score,
    generate_smart_replies,
    rewrite_text,
)

router = APIRouter(prefix="/api", tags=["AI"])


async def _get_or_default_ai_settings(db: AsyncSession, user_id: str) -> dict:
    row = (await db.execute(select(UserAISettings).where(UserAISettings.user_id == user_id))).scalar_one_or_none()
    return {
        "ai_enabled": bool(row.ai_enabled) if row else True,
        "smart_replies_enabled": bool(row.smart_replies_enabled) if row else True,
        "summaries_enabled": bool(row.summaries_enabled) if row else True,
        "rewrite_enabled": bool(row.rewrite_enabled) if row else True,
        "assistant_enabled": bool(row.assistant_enabled) if row else True,
        "preferred_tone": row.preferred_tone if row else "neutral",
    }


@router.get("/users/me/ai-settings", summary="Get my AI privacy and opt-out settings")
async def get_ai_settings(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _get_or_default_ai_settings(db, user.id)


@router.put("/users/me/ai-settings", summary="Update my AI privacy and opt-out settings")
async def update_ai_settings(
    payload: AISettingsUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(select(UserAISettings).where(UserAISettings.user_id == user.id))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not row:
        row = UserAISettings(user_id=user.id, updated_at=now)
        db.add(row)
    changes = payload.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if v is not None:
            setattr(row, k, v)
    row.updated_at = now
    await db.commit()
    return await _get_or_default_ai_settings(db, user.id)


@router.post("/search/semantic", summary="AI-01: Semantic recall across authorized messages")
async def semantic_search(
    payload: SemanticSearchRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.conversation_id:
        conv = await is_member(db, payload.conversation_id, user)
        conv_ids = [conv.id]
    else:
        all_convs = (await db.execute(select(Conversation))).scalars().all()
        conv_ids = [c.id for c in all_convs if user.id in {str(p) for p in (c.participants or [])}]
    if not conv_ids:
        return {"items": [], "provider": "local_fallback"}

    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id.in_(conv_ids),
                Message.is_deleted.is_(False),
                Message.is_deleted_for_everyone.is_(False),
                Message.message_type == "text",
                or_(Message.expires_at.is_(None), Message.expires_at > now),
            )
            .order_by(Message.created_at.desc())
            .limit(400)
        )
    ).scalars().all()

    scored = []
    for m in rows:
        if user.id in [str(x) for x in (m.deleted_for_user_ids or [])]:
            continue
        score = compute_similarity_score(payload.query, m.content or "")
        if score > 0:
            scored.append(
                {
                    "message_id": m.id,
                    "conversation_id": m.conversation_id,
                    "sender_id": m.sender_id,
                    "content": m.content,
                    "created_at": m.created_at,
                    "score": score,
                }
            )
    scored.sort(key=lambda x: x["score"], reverse=True)
    return {"items": scored[: payload.limit], "provider": "local_fallback"}


@router.post("/ai/smart-replies", summary="AI-02: Generate draft-only smart reply suggestions")
async def smart_replies(
    payload: SmartReplyRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ai_cfg = await _get_or_default_ai_settings(db, user.id)
    if not ai_cfg["ai_enabled"] or not ai_cfg["smart_replies_enabled"]:
        raise HTTPException(status_code=403, detail={"code": "AI_DISABLED", "message": "Smart replies are disabled in your AI settings"})

    conv = await is_member(db, payload.conversation_id, user)
    now = datetime.now(timezone.utc)
    recent = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id == conv.id,
                Message.is_deleted.is_(False),
                Message.is_deleted_for_everyone.is_(False),
                Message.message_type == "text",
                or_(Message.expires_at.is_(None), Message.expires_at > now),
            )
            .order_by(Message.created_at.desc())
            .limit(10)
        )
    ).scalars().all()
    context_texts = [m.content for m in reversed(recent) if m.content and user.id not in [str(x) for x in (m.deleted_for_user_ids or [])]]
    suggestions, provider = generate_smart_replies(context_texts, payload.tone)
    return {
        "conversation_id": conv.id,
        "tone": payload.tone,
        "suggestions": suggestions,
        "draft_only": True,
        "provider": provider,
    }


@router.post("/ai/rewrite", summary="AI-05: Rewrite a message draft in a selected tone")
async def rewrite_draft(
    payload: RewriteRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ai_cfg = await _get_or_default_ai_settings(db, user.id)
    if not ai_cfg["ai_enabled"] or not ai_cfg["rewrite_enabled"]:
        raise HTTPException(status_code=403, detail={"code": "AI_DISABLED", "message": "Tone assistant is disabled in your AI settings"})

    rewritten, provider = rewrite_text(payload.text, payload.tone)
    return {
        "original": payload.text,
        "rewritten": rewritten,
        "tone": payload.tone,
        "draft_only": True,
        "provider": provider,
    }


@router.get("/conversations/{conversation_id}/catch-up", summary="AI-03: Generate unread catch-up summary")
async def conversation_catch_up(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ai_cfg = await _get_or_default_ai_settings(db, user.id)
    if not ai_cfg["ai_enabled"] or not ai_cfg["summaries_enabled"]:
        raise HTTPException(status_code=403, detail={"code": "AI_DISABLED", "message": "Catch-up summaries are disabled in your AI settings"})

    conv = await is_member(db, conversation_id, user)
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id == conv.id,
                Message.sender_id != user.id,
                Message.is_deleted.is_(False),
                Message.is_deleted_for_everyone.is_(False),
                Message.message_type != "system",
                or_(Message.expires_at.is_(None), Message.expires_at > now),
            )
            .order_by(Message.created_at.asc())
            .limit(200)
        )
    ).scalars().all()
    unread = [
        {"id": m.id, "sender_id": m.sender_id, "content": m.content, "attachment_id": m.attachment_id}
        for m in rows
        if user.id not in [str(x) for x in (m.read_by or [])]
        and user.id not in [str(x) for x in (m.deleted_for_user_ids or [])]
    ]
    summary = build_catchup_summary(unread)
    if unread:
        db.add(
            ConversationSummary(
                user_id=user.id,
                conversation_id=conv.id,
                start_message_id=unread[0]["id"],
                end_message_id=unread[-1]["id"],
                payload_json=summary,
                model_version=summary["provider"],
                status="completed",
                created_at=now,
            )
        )
        await db.commit()
    return {"conversation_id": conv.id, **summary}


@router.post("/assistant/query", summary="AI-06: Personal AI communication assistant (read-only scoped recall)")
async def assistant_query(
    payload: AssistantQueryRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ai_cfg = await _get_or_default_ai_settings(db, user.id)
    if not ai_cfg["ai_enabled"] or not ai_cfg["assistant_enabled"]:
        raise HTTPException(status_code=403, detail={"code": "AI_DISABLED", "message": "Assistant is disabled in your AI settings"})

    search_res = await semantic_search(
        SemanticSearchRequest(query=payload.query, conversation_id=payload.conversation_id, limit=5),
        user,
        db,
    )
    matches = search_res["items"]
    if not matches:
        answer = "I couldn't find any authorized messages matching your question."
    else:
        answer = f"Found {len(matches)} relevant authorized message(s). Top match: \"{(matches[0]['content'] or '')[:140]}\""
    return {
        "answer": answer,
        "citations": matches,
        "actions_executed": False,
        "provider": search_res["provider"],
    }
