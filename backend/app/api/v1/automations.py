"""Follow-up sequences API."""

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, NotFoundException
from app.dependencies.auth import ensure_org_record_access, require_authenticated
from app.models.lead import Lead
from app.models.organization import OrganizationRole
from app.models.phase3 import AutomationEnrollment, AutomationSequence, AutomationStep, EnrollmentStatus
from app.models.user import User
from app.services.automations import engine
from app.services.broadcasts.service import snapshot_template
from app.services.integrations.meta_whatsapp import MetaWhatsAppService

router = APIRouter(prefix="/automations", tags=["Automations"])
EDITORS = [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]


def _require_enabled() -> None:
    if not settings.AUTOMATIONS_ENABLED:
        raise NotFoundException("Follow-up automations are not enabled on this server.")


class StepIn(BaseModel):
    delay_minutes: int = Field(..., ge=-60 * 24 * 14, le=60 * 24 * 90)
    message_kind: Literal["TEXT", "TEMPLATE", "TEXT_OR_TEMPLATE"]
    text_body: str | None = Field(None, max_length=4000)
    template_name: str | None = None
    template_language: str | None = None
    variable_mapping: dict[str, dict[str, Any]] = Field(default_factory=dict)
    header_media: dict[str, Any] | None = None
    skip_if_window_closed: bool = True

    @model_validator(mode="after")
    def _check(self) -> "StepIn":
        if self.message_kind in ("TEXT", "TEXT_OR_TEMPLATE") and not (self.text_body or "").strip():
            raise ValueError("Text steps need a message.")
        if self.message_kind in ("TEMPLATE", "TEXT_OR_TEMPLATE") and not self.template_name:
            raise ValueError("Template steps need an approved template.")
        return self


class SequenceIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(None, max_length=2000)
    trigger_type: Literal["NO_REPLY", "MEETING_BOOKED", "STATUS_CHANGED", "MANUAL", "CUSTOM_DATE"]
    trigger_config: dict[str, Any] = Field(default_factory=dict)
    entry_filter: dict[str, Any] = Field(default_factory=dict)
    exit_rules: dict[str, Any] = Field(default_factory=dict)
    ignore_quiet_hours: bool = False
    steps: list[StepIn] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _check(self) -> "SequenceIn":
        if len(self.steps) > settings.AUTOMATION_MAX_STEPS:
            raise ValueError(f"A sequence can have at most {settings.AUTOMATION_MAX_STEPS} steps.")
        delays = [s.delay_minutes for s in self.steps]
        if delays != sorted(delays):
            raise ValueError("Steps must be in time order.")
        negative_ok = self.trigger_type == "MEETING_BOOKED" and self.trigger_config.get("anchor") == "MEETING_START"
        if not negative_ok and any(d < 0 for d in delays):
            raise ValueError("Only meeting reminders (timed from the meeting start) can be scheduled before the trigger.")
        cfg = self.trigger_config
        if self.trigger_type == "NO_REPLY" and not 1 <= int(cfg.get("hours", 24)) <= 24 * 30:
            raise ValueError("No-reply wait must be between 1 hour and 30 days.")
        if self.trigger_type == "STATUS_CHANGED" and not cfg.get("to_statuses"):
            raise ValueError("Pick at least one status.")
        if self.trigger_type == "CUSTOM_DATE" and not cfg.get("field_key"):
            raise ValueError("Pick the date field (e.g. birthday).")
        return self


class StepOut(BaseModel):
    id: uuid.UUID
    position: int
    delay_minutes: int
    message_kind: str
    text_body: str | None
    template_snapshot: dict[str, Any] | None
    variable_mapping: dict[str, Any]
    header_media: dict[str, Any] | None
    skip_if_window_closed: bool

    model_config = {"from_attributes": True}


class SequenceOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    trigger_type: str
    trigger_config: dict[str, Any]
    entry_filter: dict[str, Any]
    exit_rules: dict[str, Any]
    ignore_quiet_hours: bool
    enrolled_count: int
    completed_count: int
    cancelled_count: int
    replied_count: int
    created_at: datetime
    updated_at: datetime
    steps: list[StepOut]

    model_config = {"from_attributes": True}


async def _get(db: AsyncSession, sid: uuid.UUID, user: User, edit: bool = False) -> AutomationSequence:
    seq = await db.get(AutomationSequence, sid)
    if not seq:
        raise NotFoundException("Sequence not found")
    await ensure_org_record_access(seq.organization_id, user, db)
    if edit:
        await _resolve_authorized_org_id(seq.organization_id, user, db, required_roles=EDITORS)
    return seq


async def _build_steps(db: AsyncSession, org_id: uuid.UUID, steps: list[StepIn]) -> list[AutomationStep]:
    templates: list[dict[str, Any]] | None = None
    out = []
    for i, s in enumerate(steps):
        snapshot = None
        if s.template_name:
            if templates is None:
                templates = await MetaWhatsAppService.list_templates(org_id, db)
            match = next((t for t in templates if t["name"] == s.template_name
                          and (not s.template_language or t["language"] == s.template_language)), None)
            if not match or match["status"] != "APPROVED":
                raise BadRequestException(f"Step {i + 1}: template '{s.template_name}' isn't approved.")
            snapshot = snapshot_template(match)
        out.append(AutomationStep(
            position=i + 1, delay_minutes=s.delay_minutes, message_kind=s.message_kind, text_body=s.text_body,
            template_snapshot=snapshot, variable_mapping=s.variable_mapping, header_media=s.header_media,
            skip_if_window_closed=s.skip_if_window_closed,
        ))
    return out


@router.get("", response_model=list[SequenceOut])
async def list_sequences(organization_id: uuid.UUID | None = Query(None),
                         current_user: User = Depends(require_authenticated),
                         db: AsyncSession = Depends(get_db_session)) -> list[AutomationSequence]:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    res = await db.execute(select(AutomationSequence).where(AutomationSequence.organization_id == org_id)
                           .order_by(AutomationSequence.created_at.desc()))
    return list(res.scalars().all())


@router.post("", response_model=SequenceOut, status_code=201)
async def create_sequence(payload: SequenceIn, organization_id: uuid.UUID | None = Query(None),
                          current_user: User = Depends(require_authenticated),
                          db: AsyncSession = Depends(get_db_session)) -> AutomationSequence:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db, required_roles=EDITORS)
    seq = AutomationSequence(
        organization_id=org_id, name=payload.name, description=payload.description, is_active=False,
        trigger_type=payload.trigger_type, trigger_config=payload.trigger_config, entry_filter=payload.entry_filter,
        exit_rules={**engine.DEFAULT_EXIT, **payload.exit_rules}, ignore_quiet_hours=payload.ignore_quiet_hours,
        channels=["WHATSAPP"], created_by=current_user.id,
    )
    seq.steps = await _build_steps(db, org_id, payload.steps)
    db.add(seq)
    await db.commit()
    await db.refresh(seq)
    return seq


@router.get("/{sequence_id}", response_model=SequenceOut)
async def get_sequence(sequence_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                       db: AsyncSession = Depends(get_db_session)) -> AutomationSequence:
    return await _get(db, sequence_id, current_user)


@router.put("/{sequence_id}", response_model=SequenceOut)
async def update_sequence(sequence_id: uuid.UUID, payload: SequenceIn,
                          current_user: User = Depends(require_authenticated),
                          db: AsyncSession = Depends(get_db_session)) -> AutomationSequence:
    seq = await _get(db, sequence_id, current_user, edit=True)
    seq.name, seq.description = payload.name, payload.description
    seq.trigger_type, seq.trigger_config = payload.trigger_type, payload.trigger_config
    seq.entry_filter, seq.exit_rules = payload.entry_filter, {**engine.DEFAULT_EXIT, **payload.exit_rules}
    seq.ignore_quiet_hours = payload.ignore_quiet_hours
    seq.steps = await _build_steps(db, seq.organization_id, payload.steps)
    # Active enrollments continue by position; positions beyond the new step count simply complete.
    await db.commit()
    await db.refresh(seq)
    return seq


class ActiveIn(BaseModel):
    is_active: bool


@router.put("/{sequence_id}/active", response_model=SequenceOut)
async def set_active(sequence_id: uuid.UUID, payload: ActiveIn, current_user: User = Depends(require_authenticated),
                     db: AsyncSession = Depends(get_db_session)) -> AutomationSequence:
    seq = await _get(db, sequence_id, current_user, edit=True)
    seq.is_active = payload.is_active
    if not payload.is_active:
        rows = (await db.execute(select(AutomationEnrollment).where(
            AutomationEnrollment.sequence_id == seq.id, AutomationEnrollment.status == EnrollmentStatus.ACTIVE))).scalars().all()
        for enr in rows:
            await engine.cancel(db, enr, "SEQUENCE_PAUSED")
    await db.commit()
    await db.refresh(seq)
    return seq


@router.delete("/{sequence_id}", status_code=204)
async def delete_sequence(sequence_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                          db: AsyncSession = Depends(get_db_session)) -> Response:
    seq = await _get(db, sequence_id, current_user, edit=True)
    await db.delete(seq)
    await db.commit()
    return Response(status_code=204)


class EnrollIn(BaseModel):
    lead_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=1000)


@router.post("/{sequence_id}/enroll")
async def enroll_leads(sequence_id: uuid.UUID, payload: EnrollIn, current_user: User = Depends(require_authenticated),
                       db: AsyncSession = Depends(get_db_session)) -> dict:
    seq = await _get(db, sequence_id, current_user, edit=True)
    if not seq.is_active:
        raise BadRequestException("Turn the sequence on first.")
    count = await engine.enroll_manual(db, seq, payload.lead_ids)
    await db.commit()
    return {"enrolled": count, "skipped": len(payload.lead_ids) - count}


@router.get("/{sequence_id}/enrollments")
async def enrollments(sequence_id: uuid.UUID, status: str | None = Query(None),
                      limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                      current_user: User = Depends(require_authenticated),
                      db: AsyncSession = Depends(get_db_session)) -> dict:
    seq = await _get(db, sequence_id, current_user)
    q = select(AutomationEnrollment, Lead.name, Lead.whatsapp_phone).join(Lead, Lead.id == AutomationEnrollment.lead_id) \
        .where(AutomationEnrollment.sequence_id == seq.id)
    if status:
        q = q.where(AutomationEnrollment.status == status)
    rows = (await db.execute(q.order_by(AutomationEnrollment.created_at.desc()).limit(limit).offset(offset))).all()
    return {"items": [{
        "id": str(e.id), "lead_id": str(e.lead_id), "lead_name": n, "phone": p, "status": e.status,
        "current_position": e.current_position, "next_run_at": e.next_run_at, "cancel_reason": e.cancel_reason,
        "last_error": e.last_error, "history": e.history, "created_at": e.created_at,
        "conversation_id": str(e.conversation_id) if e.conversation_id else None,
    } for e, n, p in rows]}


@router.post("/enrollments/{enrollment_id}/cancel")
async def cancel_enrollment(enrollment_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                            db: AsyncSession = Depends(get_db_session)) -> dict:
    enr = await db.get(AutomationEnrollment, enrollment_id)
    if not enr:
        raise NotFoundException("Enrollment not found")
    await ensure_org_record_access(enr.organization_id, current_user, db)
    await engine.cancel(db, enr, "MANUAL")
    await db.commit()
    return {"status": enr.status}


@router.get("/leads/{lead_id}/enrollments")
async def lead_enrollments(lead_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                           db: AsyncSession = Depends(get_db_session)) -> list[dict]:
    lead = await db.get(Lead, lead_id)
    if not lead:
        raise NotFoundException("Lead not found")
    await ensure_org_record_access(lead.organization_id, current_user, db)
    rows = (await db.execute(
        select(AutomationEnrollment, AutomationSequence.name)
        .join(AutomationSequence, AutomationSequence.id == AutomationEnrollment.sequence_id)
        .where(AutomationEnrollment.lead_id == lead_id).order_by(AutomationEnrollment.created_at.desc()).limit(20)
    )).all()
    return [{"id": str(e.id), "sequence_id": str(e.sequence_id), "sequence_name": n, "status": e.status,
             "next_run_at": e.next_run_at, "cancel_reason": e.cancel_reason} for e, n in rows]
