"""Pydantic schemas for the AI Copilot feature."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.copilot import ProposalStatus


# ── Ops ──────────────────────────────────────────────────────────────────────

class CopilotOp(BaseModel):
    """A single atomic patch operation on the playbook."""
    op: str  # set | add | update | remove | add | replace_section | remove_section
    path: str  # e.g. "services_and_pricing", "communication_config.tone"
    match: dict[str, Any] | None = None  # for update/remove: {name: ...} or {topic: ...}
    value: Any | None = None
    reason: str | None = None


# ── Copilot turn ─────────────────────────────────────────────────────────────

class CopilotTurn(BaseModel):
    """Structured response from one Copilot LLM call."""
    kind: str  # "answer" | "clarify" | "proposal"
    message: str
    summary: str | None = None
    ops: list[CopilotOp] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ── Session ───────────────────────────────────────────────────────────────────

class SessionCreate(BaseModel):
    pass  # org resolved from auth


class SessionResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    messages: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ── Message / Chat turn ────────────────────────────────────────────────────

class MessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class MessageResponse(BaseModel):
    session_id: uuid.UUID
    turn: CopilotTurn
    proposal_id: uuid.UUID | None = None
    proposal_status: ProposalStatus | None = None


# ── Proposal ──────────────────────────────────────────────────────────────────

class ProposalResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    session_id: uuid.UUID
    base_version_id: uuid.UUID
    summary: str
    ops: list[CopilotOp]
    before_snapshot: dict[str, Any] | None = None
    after_snapshot: dict[str, Any] | None = None
    status: ProposalStatus
    applied_version_id: uuid.UUID | None = None
    preview_results: dict[str, Any] | None = None
    warnings: list[str] | None = None
    created_at: datetime
    decided_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


# ── Preview ───────────────────────────────────────────────────────────────────

class PreviewRequest(BaseModel):
    message: str = Field(..., min_length=1)
    history: list[dict[str, str]] = Field(default_factory=list)


class PreviewResponse(BaseModel):
    proposal_id: uuid.UUID
    sample_message: str
    before_reply: str
    after_reply: str
    suggested_messages: list[str] = Field(default_factory=list)


# ── Diff ─────────────────────────────────────────────────────────────────────

class FieldDiff(BaseModel):
    path: str
    before: Any
    after: Any


class VersionDiffResponse(BaseModel):
    version_id: uuid.UUID
    against_version_id: uuid.UUID | None = None
    diffs: list[FieldDiff]


# ── Draft status ──────────────────────────────────────────────────────────────

class DraftStatusResponse(BaseModel):
    has_draft: bool
    change_source: str | None = None
    updated_at: datetime | None = None
