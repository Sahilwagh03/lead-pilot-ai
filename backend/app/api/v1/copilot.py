"""AI Copilot REST API endpoints."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, ForbiddenException
from app.dependencies.auth import require_authenticated
from app.models.copilot import CopilotProposal, ProposalStatus
from app.models.organization import OrganizationRole
from app.models.user import User
from app.repositories.playbook_repository import PlaybookRepository
from app.schemas.copilot import (
    DraftStatusResponse,
    MessageRequest,
    MessageResponse,
    PreviewRequest,
    PreviewResponse,
    ProposalResponse,
    SessionCreate,
    SessionResponse,
    VersionDiffResponse,
    FieldDiff,
    CopilotTurn,
)
from app.services.copilot.service import CopilotService
from sqlalchemy import select

router = APIRouter(prefix="/copilot", tags=["AI Copilot"])


def _require_copilot_enabled() -> None:
    if not getattr(settings, "COPILOT_ENABLED", True):
        raise BadRequestException("The AI Copilot is not enabled on this server.")


# ── Sessions ──────────────────────────────────────────────────────────────────

@router.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> SessionResponse:
    """Start a new Copilot session for the organization."""
    _require_copilot_enabled()
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    service = CopilotService(db)
    sess = await service.create_session(target_org_id, current_user.id)
    await db.commit()
    await db.refresh(sess)
    return SessionResponse.model_validate(sess)


@router.get("/sessions/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> SessionResponse:
    """Fetch a Copilot session with its messages."""
    _require_copilot_enabled()
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    service = CopilotService(db)
    sess = await service.get_session(session_id, target_org_id)
    return SessionResponse.model_validate(sess)


@router.post("/sessions/{session_id}/messages", response_model=MessageResponse)
async def send_message(
    session_id: uuid.UUID,
    payload: MessageRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    """Send a message to the Copilot. Returns a CopilotTurn and optionally a proposal."""
    _require_copilot_enabled()
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    service = CopilotService(db)
    turn, proposal = await service.chat_turn(
        session_id=session_id,
        organization_id=target_org_id,
        user_id=current_user.id,
        user_message=payload.content,
    )
    return MessageResponse(
        session_id=session_id,
        turn=turn,
        proposal_id=proposal.id if proposal else None,
        proposal_status=proposal.status if proposal else None,
    )


# ── Proposals ─────────────────────────────────────────────────────────────────

@router.post("/proposals/{proposal_id}/preview", response_model=PreviewResponse)
async def preview_proposal(
    proposal_id: uuid.UUID,
    payload: PreviewRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> PreviewResponse:
    """Run before/after AI replies for a proposal to preview the effect."""
    _require_copilot_enabled()
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, db)

    result = await db.execute(
        select(CopilotProposal).where(
            CopilotProposal.id == proposal_id,
            CopilotProposal.organization_id == target_org_id,
        )
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        from app.core.exceptions import NotFoundException
        raise NotFoundException("Proposal not found")

    from app.services.ai.preview import run_preview
    before_reply = await run_preview(
        session=db,
        organization_id=target_org_id,
        message=payload.message,
        history=payload.history,
        version_snapshot=proposal.before_snapshot,
    )
    after_reply = await run_preview(
        session=db,
        organization_id=target_org_id,
        message=payload.message,
        history=payload.history,
        version_snapshot=proposal.after_snapshot,
    )

    # Suggest 2–3 related sample messages based on ops
    suggested = _suggest_messages(proposal.ops or [], payload.message)

    return PreviewResponse(
        proposal_id=proposal_id,
        sample_message=payload.message,
        before_reply=before_reply,
        after_reply=after_reply,
        suggested_messages=suggested,
    )


def _suggest_messages(ops: list[dict], current_message: str) -> list[str]:
    """Generate sample test messages relevant to the ops."""
    suggestions = []
    for op in ops[:3]:
        path = op.get("path", "")
        value = op.get("value")
        if "pricing" in path or "services" in path:
            name = (op.get("match") or {}).get("name") or (value or {}).get("name", "service")
            suggestions.append(f"How much does {name} cost?")
            suggestions.append(f"What's included in the {name} package?")
        elif "tone" in path:
            suggestions.append("Hi, I want to know more about your services")
        elif "policies" in path:
            topic = (op.get("match") or {}).get("topic") or "your policy"
            suggestions.append(f"What is your {topic}?")
        elif "handoff" in path:
            suggestions.append("Can I talk to someone from your team?")
    seen = set()
    result = []
    for s in suggestions:
        if s not in seen and s != current_message:
            seen.add(s)
            result.append(s)
    return result[:3]


@router.post("/proposals/{proposal_id}/apply", response_model=dict)
async def apply_proposal(
    proposal_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> dict:
    """Apply a pending Copilot proposal, publishing a new playbook version."""
    _require_copilot_enabled()
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, db,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN],
    )
    service = CopilotService(db)
    new_version = await service.apply_proposal(proposal_id, target_org_id, current_user.id)
    return {
        "status": "applied",
        "new_version_id": str(new_version.id),
        "version_number": new_version.version_number,
        "summary": new_version.change_summary,
    }


@router.post("/proposals/{proposal_id}/discard", response_model=ProposalResponse)
async def discard_proposal(
    proposal_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> ProposalResponse:
    """Discard a pending proposal without making any changes."""
    _require_copilot_enabled()
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    service = CopilotService(db)
    proposal = await service.discard_proposal(proposal_id, target_org_id)
    return ProposalResponse.model_validate(proposal)


@router.post("/undo", response_model=dict)
async def undo_last_copilot_change(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> dict:
    """Undo the most recent Copilot-applied version (rolls back to its parent)."""
    _require_copilot_enabled()
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, db,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN],
    )
    service = CopilotService(db)
    version = await service.undo_copilot_version(target_org_id, current_user.id)
    return {
        "status": "rolled_back",
        "active_version_id": str(version.id),
        "version_number": version.version_number,
    }


# ── Playbook diff and draft status ────────────────────────────────────────────

@router.get("/playbook/versions/{version_id}/diff", response_model=VersionDiffResponse)
async def get_version_diff(
    version_id: uuid.UUID,
    against: str = Query("parent", description="'parent' or a version ID"),
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> VersionDiffResponse:
    """Field-level diff between a version and its parent (or a specified version)."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    repo = PlaybookRepository(db)
    version = await repo.get_version_by_id(version_id)
    if not version:
        from app.core.exceptions import NotFoundException
        raise NotFoundException("Version not found")

    if against == "parent" and version.parent_version_id:
        compare_id = version.parent_version_id
    elif against != "parent":
        try:
            compare_id = uuid.UUID(against)
        except ValueError:
            raise BadRequestException("Invalid 'against' parameter.")
    else:
        compare_id = None

    compare_version = await repo.get_version_by_id(compare_id) if compare_id else None

    diffs = _compute_diff(version, compare_version)
    return VersionDiffResponse(
        version_id=version_id,
        against_version_id=compare_id,
        diffs=diffs,
    )


@router.get("/playbook/draft/status", response_model=DraftStatusResponse)
async def get_draft_status(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> DraftStatusResponse:
    """Return whether a draft exists and its provenance (for the Copilot draft banner)."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    repo = PlaybookRepository(db)
    pb = await repo.get_or_create_playbook(target_org_id)
    await db.commit()
    draft = await repo.get_draft_version(pb.id)
    if not draft:
        return DraftStatusResponse(has_draft=False)
    return DraftStatusResponse(
        has_draft=True,
        change_source=draft.change_source,
        updated_at=draft.created_at,
    )


def _compute_diff(
    version: "BusinessPlaybookVersion",
    compare: "BusinessPlaybookVersion | None",
) -> list[FieldDiff]:
    """Compute field-level diffs between two versions."""
    import json
    from app.models.business_playbook import BusinessPlaybookVersion

    fields = [
        "company_profile",
        "services_and_pricing",
        "portfolio_items",
        "communication_config",
        "qualification_config",
        "business_policies",
        "handoff_config",
        "additional_knowledge",
    ]
    diffs = []
    for field in fields:
        v_val = getattr(version, field, None)
        c_val = getattr(compare, field, None) if compare else None
        if json.dumps(v_val, sort_keys=True) != json.dumps(c_val, sort_keys=True):
            diffs.append(FieldDiff(path=field, before=c_val, after=v_val))
    return diffs
