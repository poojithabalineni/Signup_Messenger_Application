"""COL-02: Structured Group Decision Engine router."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import DecisionOption, DecisionProposal, DecisionRecord, DecisionVote, Message, User
from app.routers.conversations import is_member
from app.schemas import ProposalCreate, VoteRequest
from app.security import get_current_user
from app.utils import parse_uuid
from app.websocket_manager import manager

router = APIRouter(prefix="/api", tags=["DECISIONS"])


async def _serialize_proposal(db: AsyncSession, proposal: DecisionProposal, viewer_id: str) -> dict:
    options = (
        await db.execute(
            select(DecisionOption).where(DecisionOption.proposal_id == proposal.id).order_by(DecisionOption.position.asc())
        )
    ).scalars().all()
    votes = (await db.execute(select(DecisionVote).where(DecisionVote.proposal_id == proposal.id))).scalars().all()
    record = (
        await db.execute(select(DecisionRecord).where(DecisionRecord.proposal_id == proposal.id))
    ).scalar_one_or_none()

    counts: dict[str, int] = {o.id: 0 for o in options}
    voters_by_opt: dict[str, list[str]] = {o.id: [] for o in options}
    my_votes: list[str] = []
    for v in votes:
        if v.option_id in counts:
            counts[v.option_id] += 1
            if not proposal.is_anonymous:
                voters_by_opt[v.option_id].append(v.voter_id)
        if v.voter_id == viewer_id:
            my_votes.append(v.option_id)

    return {
        "id": proposal.id,
        "conversation_id": proposal.conversation_id,
        "created_by": proposal.created_by,
        "title": proposal.title,
        "description": proposal.description,
        "voting_mode": proposal.voting_mode,
        "is_anonymous": proposal.is_anonymous,
        "status": proposal.status,
        "deadline_at": proposal.deadline_at,
        "closed_at": proposal.closed_at,
        "created_at": proposal.created_at,
        "my_votes": my_votes,
        "total_votes": len(votes),
        "options": [
            {
                "id": o.id,
                "label": o.label,
                "vote_count": counts.get(o.id, 0),
                "voter_ids": [] if proposal.is_anonymous else voters_by_opt.get(o.id, []),
            }
            for o in options
        ],
        "decision_record": (
            {
                "winning_option_id": record.winning_option_id,
                "winning_label": record.winning_label,
                "total_votes": record.total_votes,
                "summary": record.summary,
                "closed_by": record.closed_by,
                "decided_at": record.decided_at,
            }
            if record
            else None
        ),
    }


@router.get("/conversations/{conversation_id}/proposals", summary="List proposals in a conversation")
async def list_proposals(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    proposals = (
        await db.execute(
            select(DecisionProposal)
            .where(DecisionProposal.conversation_id == conv.id)
            .order_by(DecisionProposal.created_at.desc())
        )
    ).scalars().all()
    items = [await _serialize_proposal(db, p, user.id) for p in proposals]
    return {"items": items}


@router.post("/conversations/{conversation_id}/proposals", status_code=201, summary="Create a decision proposal")
async def create_proposal(
    conversation_id: str,
    payload: ProposalCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = await is_member(db, conversation_id, user)
    cleaned_opts = [opt.strip() for opt in payload.options if opt and opt.strip()]
    if len(cleaned_opts) < 2:
        raise HTTPException(status_code=422, detail={"code": "INVALID_OPTIONS", "message": "At least two non-empty options are required"})
    now = datetime.now(timezone.utc)
    proposal = DecisionProposal(
        conversation_id=conv.id,
        created_by=user.id,
        title=payload.title.strip(),
        description=(payload.description or "").strip() or None,
        voting_mode=payload.voting_mode,
        is_anonymous=payload.is_anonymous,
        status="open",
        deadline_at=payload.deadline_at,
        created_at=now,
    )
    db.add(proposal)
    await db.flush()
    for idx, label in enumerate(cleaned_opts):
        db.add(DecisionOption(proposal_id=proposal.id, label=label[:200], position=idx))

    # Also post the poll directly into the conversation message timeline
    poll_msg = Message(
        conversation_id=conv.id,
        sender_id=user.id,
        message_type="poll",
        content=proposal.title,
        poll_id=proposal.id,
        read_by=[user.id],
        delivered_to=[user.id],
        created_at=now,
        updated_at=now,
    )
    db.add(poll_msg)
    await db.flush()
    conv.last_message_id = poll_msg.id
    conv.last_message_at = now
    conv.updated_at = now

    await db.commit()
    await db.refresh(proposal)
    await db.refresh(poll_msg)
    serialized = await _serialize_proposal(db, proposal, user.id)

    from app.routers.messages import detailed_message_response
    poll_msg_payload = await detailed_message_response(db, poll_msg, user.id)
    await manager.broadcast(conv.id, {"event": "message.received", "data": poll_msg_payload})
    await manager.broadcast(conv.id, {"event": "proposal.updated", "data": serialized})
    return serialized


@router.post("/proposals/{proposal_id}/votes", summary="Cast or update vote on a proposal")
async def cast_vote(
    proposal_id: str,
    payload: VoteRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pid = parse_uuid(proposal_id, "proposal_id")
    proposal = (
        await db.execute(select(DecisionProposal).where(DecisionProposal.id == pid).with_for_update())
    ).scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail={"code": "PROPOSAL_NOT_FOUND", "message": "Proposal not found"})
    await is_member(db, proposal.conversation_id, user)

    now = datetime.now(timezone.utc)
    if proposal.status != "open":
        raise HTTPException(status_code=409, detail={"code": "PROPOSAL_CLOSED", "message": "This proposal is already closed"})
    if proposal.deadline_at and proposal.deadline_at <= now:
        raise HTTPException(status_code=409, detail={"code": "PROPOSAL_EXPIRED", "message": "The voting deadline has passed"})

    chosen = list(dict.fromkeys(parse_uuid(oid, "option_id") for oid in payload.option_ids))
    if proposal.voting_mode == "single" and len(chosen) > 1:
        raise HTTPException(status_code=422, detail={"code": "SINGLE_CHOICE_ONLY", "message": "Only one option can be selected"})

    valid_options = {
        o.id
        for o in (await db.execute(select(DecisionOption).where(DecisionOption.proposal_id == proposal.id))).scalars().all()
    }
    if not set(chosen).issubset(valid_options):
        raise HTTPException(status_code=400, detail={"code": "INVALID_OPTION", "message": "Selected option does not belong to this proposal"})

    await db.execute(delete(DecisionVote).where(DecisionVote.proposal_id == proposal.id, DecisionVote.voter_id == user.id))
    for oid in chosen:
        db.add(DecisionVote(proposal_id=proposal.id, option_id=oid, voter_id=user.id, created_at=now))
    await db.commit()
    serialized = await _serialize_proposal(db, proposal, user.id)
    await manager.broadcast(proposal.conversation_id, {"event": "proposal.updated", "data": serialized})
    return serialized


@router.post("/proposals/{proposal_id}/close", summary="Close a proposal and record final decision")
async def close_proposal(
    proposal_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pid = parse_uuid(proposal_id, "proposal_id")
    proposal = (
        await db.execute(select(DecisionProposal).where(DecisionProposal.id == pid).with_for_update())
    ).scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail={"code": "PROPOSAL_NOT_FOUND", "message": "Proposal not found"})
    conv = await is_member(db, proposal.conversation_id, user)
    is_admin = user.id in {str(a) for a in (conv.administrators or [])}
    if proposal.created_by != user.id and not is_admin:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": "Only the creator or a group admin can close this proposal"})
    if proposal.status == "closed":
        return await _serialize_proposal(db, proposal, user.id)

    now = datetime.now(timezone.utc)
    options = (
        await db.execute(
            select(DecisionOption).where(DecisionOption.proposal_id == proposal.id).order_by(DecisionOption.position.asc())
        )
    ).scalars().all()
    votes = (await db.execute(select(DecisionVote).where(DecisionVote.proposal_id == proposal.id))).scalars().all()
    counts = {o.id: 0 for o in options}
    for v in votes:
        if v.option_id in counts:
            counts[v.option_id] += 1

    winner = max(options, key=lambda o: (counts.get(o.id, 0), -o.position), default=None) if votes else None
    summary = (
        f"Approved: {winner.label} ({counts[winner.id]} vote(s))"
        if winner
        else "Closed with no votes cast."
    )
    proposal.status = "closed"
    proposal.closed_at = now
    db.add(
        DecisionRecord(
            proposal_id=proposal.id,
            winning_option_id=winner.id if winner else None,
            winning_label=winner.label if winner else None,
            total_votes=len(votes),
            summary=summary,
            closed_by=user.id,
            decided_at=now,
        )
    )
    await db.commit()
    serialized = await _serialize_proposal(db, proposal, user.id)
    await manager.broadcast(proposal.conversation_id, {"event": "proposal.updated", "data": serialized})
    return serialized
