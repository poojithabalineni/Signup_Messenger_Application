"""COL-04: Intelligent Priority Inbox router."""

import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Conversation, Message, MessageCategory, User, UserInboxRules
from app.routers.conversations import is_member
from app.schemas import InboxSettingsUpdate, MessageCategoryUpdate
from app.security import get_current_user
from app.utils import parse_uuid

router = APIRouter(prefix="/api", tags=["PRIORITY INBOX"])

DEFAULT_CATEGORY_RULES: dict[str, tuple[str, ...]] = {
    "critical": (
        "production server is down",
        "server is down",
        "production down",
        "data breach",
        "security incident",
        "critical outage",
        "system down",
    ),
    "urgent": (
        "urgent",
        "emergency",
        "asap",
        "immediately",
        "critical",
        "deadline today",
        "need your response now",
        "server outage",
        "down right now",
        "before 5 pm",
        "due today",
    ),
    "action_required": (
        "complete the deployment",
        "action required",
        "please approve",
        "sign off",
    ),
    "follow_up": (
        "follow up",
        "please send the report",
        "send the report tomorrow",
        "checking in",
        "reminder",
        "any update",
    ),
    "important": (
        "important",
        "please review",
        "approval required",
        "submission deadline",
        "decision needed",
        "client escalation",
    ),
    "work": (
        "meeting",
        "project",
        "client",
        "assignment",
        "office",
        "report",
        "task",
        "presentation",
        "deploy",
        "review",
        "sprint",
        "invoice",
    ),
    "personal": (
        "good morning",
        "good night",
        "family",
        "friends",
        "birthday",
        "dinner",
        "personal plans",
        "weekend",
        "vacation",
        "lunch",
        "movie",
    ),
    "low": (
        "no rush",
        "whenever convenient",
        "just an update",
        "fyi",
        "when you have time",
        "no hurry",
        "for your information",
    ),
}

CATEGORY_WEIGHTS: dict[str, float] = {
    "critical": 1.6,
    "urgent": 1.25,
    "action_required": 1.1,
    "important": 1.0,
    "follow_up": 0.95,
    "work": 0.85,
    "personal": 0.8,
    "low": 0.75,
}

NEGATION_PREFIX_RE = re.compile(
    r"(?:\bnot\b|\bno\b|\bnever\b|\bisn't\b|\bisnt\b|\bnon-|\bwithout\b|\bless\b)\s+(?:an?\s+|very\s+|too\s+)?$",
    re.IGNORECASE,
)


def _match_phrase(text: str, phrase: str) -> tuple[bool, bool]:
    """Return (matched, negated) using full-word boundaries and negation lookback."""
    cleaned = phrase.strip().lower()
    if not cleaned:
        return False, False
    pattern = re.compile(rf"(?<!\w){re.escape(cleaned)}(?!\w)", re.IGNORECASE)
    any_match = False
    for match in pattern.finditer(text):
        any_match = True
        prefix = text[max(0, match.start() - 28) : match.start()]
        if NEGATION_PREFIX_RE.search(prefix):
            continue
        return True, False
    return False, any_match


def _classify_message_rule_based(
    message: Message,
    username: str,
    rules: dict,
    enabled: bool,
) -> tuple[str, float, str]:
    """Deterministic word-boundary, phrase, negation-aware classifier with neutral fallback."""
    if not enabled:
        return "neutral", 1.0, "Classification disabled"
    text = (message.content or "").strip()
    if not text:
        return "neutral", 0.3, "Empty or non-text message"

    scores: dict[str, float] = {}
    reasons: dict[str, str] = {}
    negated_urgent = False

    for category, default_keywords in DEFAULT_CATEGORY_RULES.items():
        custom = rules.get(f"{category}_keywords")
        keywords = list(dict.fromkeys([*(custom or []), *default_keywords]))
        matched_phrases: list[str] = []
        for kw in keywords:
            matched, negated = _match_phrase(text, kw)
            if negated and category == "urgent":
                negated_urgent = True
            if matched:
                matched_phrases.append(kw)
        if matched_phrases:
            bonus = 0.25 if any(" " in p for p in matched_phrases) else 0.0
            scores[category] = (CATEGORY_WEIGHTS[category] + bonus) + min(0.3, 0.1 * (len(matched_phrases) - 1))
            reasons[category] = f"Matched {category} phrase: '{matched_phrases[0]}'"

    if username and re.search(rf"(?<!\w)@{re.escape(username.lower())}(?!\w)", text.lower()):
        scores["important"] = scores.get("important", 0.0) + 0.95
        reasons["important"] = "Direct mention"

    if negated_urgent and "low" in scores:
        # Explicit de-escalation ("not urgent, whenever convenient") favors low priority
        scores.pop("urgent", None)
        scores["low"] += 0.4

    if not scores:
        return "neutral", 0.4, "No specific rule matched"

    best_category = max(scores, key=lambda c: scores[c])
    raw_score = scores[best_category]
    confidence = round(min(0.99, 0.55 + raw_score * 0.25), 2)
    if confidence < 0.65:
        return "neutral", confidence, "Low confidence fallback"
    return best_category, confidence, reasons.get(best_category, f"Matched {best_category} rule")


@router.get("/users/me/inbox-settings", summary="Get my priority inbox settings")
async def get_inbox_settings(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(select(UserInboxRules).where(UserInboxRules.user_id == user.id))).scalar_one_or_none()
    return {
        "classification_enabled": bool(row.classification_enabled) if row else True,
        "rules_json": row.rules_json if row else {},
        "muted_categories": list(row.muted_categories or []) if row else [],
    }


@router.put("/users/me/inbox-settings", summary="Update my priority inbox settings")
async def update_inbox_settings(
    payload: InboxSettingsUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(select(UserInboxRules).where(UserInboxRules.user_id == user.id))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not row:
        row = UserInboxRules(
            user_id=user.id,
            classification_enabled=True,
            rules_json={},
            muted_categories=[],
            updated_at=now,
        )
        db.add(row)
    changes = payload.model_dump(exclude_unset=True)
    if "classification_enabled" in changes and changes["classification_enabled"] is not None:
        row.classification_enabled = bool(changes["classification_enabled"])
    if "rules_json" in changes and changes["rules_json"] is not None:
        row.rules_json = changes["rules_json"]
    if "muted_categories" in changes and changes["muted_categories"] is not None:
        row.muted_categories = list(dict.fromkeys(changes["muted_categories"]))
    row.updated_at = now
    await db.commit()
    return {
        "classification_enabled": bool(row.classification_enabled),
        "rules_json": row.rules_json or {},
        "muted_categories": list(row.muted_categories or []),
    }


@router.get("/inbox/priority", summary="Get prioritized inbox messages")
async def get_priority_inbox(
    category: Optional[str] = Query(default=None),
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings_row = (await db.execute(select(UserInboxRules).where(UserInboxRules.user_id == user.id))).scalar_one_or_none()
    enabled = bool(settings_row.classification_enabled) if settings_row else True
    rules = settings_row.rules_json if settings_row else {}
    muted = set(settings_row.muted_categories or []) if settings_row else set()

    all_convs = (await db.execute(select(Conversation))).scalars().all()
    my_conv_ids = [c.id for c in all_convs if user.id in {str(p) for p in (c.participants or [])}]
    if not my_conv_ids:
        return {"items": [], "muted_categories": list(muted)}

    now = datetime.now(timezone.utc)
    messages = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id.in_(my_conv_ids),
                Message.is_deleted.is_(False),
                Message.is_deleted_for_everyone.is_(False),
                Message.message_type != "system",
                or_(Message.expires_at.is_(None), Message.expires_at > now),
            )
            .order_by(Message.created_at.desc())
            .limit(limit * 2)
        )
    ).scalars().all()

    msg_ids = [m.id for m in messages]
    overrides = {}
    if msg_ids:
        cat_rows = (
            await db.execute(
                select(MessageCategory).where(
                    MessageCategory.user_id == user.id,
                    MessageCategory.message_id.in_(msg_ids),
                )
            )
        ).scalars().all()
        overrides = {r.message_id: r for r in cat_rows}

    items = []
    for msg in messages:
        if user.id in [str(x) for x in (msg.deleted_for_user_ids or [])]:
            continue
        ov = overrides.get(msg.id)
        if ov and ov.is_user_override:
            cat, conf, reason = ov.category, ov.confidence, ov.reason or "User override"
        else:
            cat, conf, reason = _classify_message_rule_based(msg, user.username, rules, enabled)
        if category and cat != category.strip().lower():
            continue
        items.append(
            {
                "message_id": msg.id,
                "conversation_id": msg.conversation_id,
                "sender_id": msg.sender_id,
                "content": msg.content,
                "message_type": msg.message_type,
                "created_at": msg.created_at,
                "category": cat,
                "confidence": conf,
                "reason": reason,
                "is_user_override": bool(ov and ov.is_user_override),
                "is_muted": cat in muted,
            }
        )
        if len(items) >= limit:
            break
    return {"items": items, "muted_categories": list(muted)}


@router.patch("/messages/{message_id}/category", summary="Manually override a message's priority category")
async def override_message_category(
    message_id: str,
    payload: MessageCategoryUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    mid = parse_uuid(message_id, "message_id")
    msg = (await db.execute(select(Message).where(Message.id == mid))).scalar_one_or_none()
    if not msg:
        raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found"})
    await is_member(db, msg.conversation_id, user)

    now = datetime.now(timezone.utc)
    row = (
        await db.execute(
            select(MessageCategory).where(MessageCategory.user_id == user.id, MessageCategory.message_id == msg.id)
        )
    ).scalar_one_or_none()
    if not row:
        row = MessageCategory(
            user_id=user.id,
            message_id=msg.id,
            category=payload.category,
            confidence=1.0,
            reason="User override",
            is_user_override=True,
            updated_at=now,
        )
        db.add(row)
    else:
        row.category = payload.category
        row.confidence = 1.0
        row.reason = "User override"
        row.is_user_override = True
        row.updated_at = now
    await db.commit()
    return {"message_id": msg.id, "category": row.category, "is_user_override": True}
