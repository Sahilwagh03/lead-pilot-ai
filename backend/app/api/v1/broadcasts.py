"""Broadcast campaigns API: drafts, audience preview, test send, launch/schedule, pause/resume, results."""

import csv
import io
import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, NotFoundException
from app.dependencies.auth import ensure_org_record_access, require_authenticated
from app.models.base import utc_now
from app.models.lead import Lead
from app.models.messaging import LeadCustomField, MediaAsset
from app.models.organization import OrganizationRole
from app.models.phase3 import BroadcastCampaign, BroadcastRecipient, CampaignStatus, RecipientStatus
from app.models.tag import Tag
from app.models.user import User
from app.services.ai.structured import AIUnavailable, generate_structured
from app.services.broadcasts.audience import audience_summary
from app.services.broadcasts.service import enqueue_dispatch, recipient_counts_sql, snapshot_template
from app.services.integrations.meta_whatsapp import MetaWhatsAppService
from app.services.messaging.phone import normalize_phone
from app.services.messaging.sender import business_name, send_template
from app.services.messaging.settings_service import get_messaging_settings
from app.services.messaging.template_renderer import (
    RenderContext,
    VariableSource,
    missing_variables,
    render_preview,
    resolve_variables,
)
from app.services.whatsapp.client import WhatsAppClient

router = APIRouter(prefix="/broadcasts", tags=["Broadcasts"])
EDITORS = [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]
LAUNCHERS = [OrganizationRole.OWNER, OrganizationRole.ADMIN]


def _require_enabled() -> None:
    if not settings.BROADCASTS_ENABLED:
        raise NotFoundException("Broadcasts are not enabled on this server.")


class CampaignOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    status: str
    audience_filter: dict[str, Any]
    template_snapshot: dict[str, Any] | None
    variable_mapping: dict[str, Any]
    header_media: dict[str, Any] | None
    reply_handling: str
    send_rate_per_second: int | None
    ignore_quiet_hours: bool
    scheduled_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    paused_reason: str | None
    total_recipients: int
    skipped_count: int
    sent_count: int
    delivered_count: int
    read_count: int
    replied_count: int
    failed_count: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CampaignIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = Field(None, max_length=2000)
    audience_filter: dict[str, Any] | None = None
    template_name: str | None = None
    template_language: str | None = None
    variable_mapping: dict[str, dict[str, Any]] | None = None
    header_media: dict[str, Any] | None = None
    reply_handling: Literal["AI", "HUMAN"] | None = None
    send_rate_per_second: int | None = Field(None, ge=1, le=80)
    ignore_quiet_hours: bool | None = None


async def _get(db: AsyncSession, cid: uuid.UUID, user: User, roles: list | None = None) -> BroadcastCampaign:
    c = await db.get(BroadcastCampaign, cid)
    if not c:
        raise NotFoundException("Campaign not found")
    await ensure_org_record_access(c.organization_id, user, db)
    if roles:
        await _resolve_authorized_org_id(c.organization_id, user, db, required_roles=roles)
    return c


async def _apply(db: AsyncSession, c: BroadcastCampaign, p: CampaignIn) -> None:
    if p.name is not None:
        c.name = p.name
    if p.description is not None:
        c.description = p.description
    if p.audience_filter is not None:
        c.audience_filter = p.audience_filter
    if p.template_name:
        templates = await MetaWhatsAppService.list_templates(c.organization_id, db)
        match = next((t for t in templates if t["name"] == p.template_name
                      and (not p.template_language or t["language"] == p.template_language)), None)
        if not match:
            raise BadRequestException("Template not found in your WhatsApp account.")
        if match["status"] != "APPROVED":
            raise BadRequestException("Only templates approved by Meta can be sent.")
        c.template_snapshot = snapshot_template(match)
    if p.variable_mapping is not None:
        c.variable_mapping = p.variable_mapping
    if p.header_media is not None:
        if p.header_media.get("asset_id"):
            asset = await db.get(MediaAsset, uuid.UUID(str(p.header_media["asset_id"])))
            if not asset or asset.organization_id != c.organization_id:
                raise BadRequestException("Header media not found.")
        c.header_media = p.header_media or None
    if p.reply_handling:
        c.reply_handling = p.reply_handling
    if p.send_rate_per_second is not None:
        c.send_rate_per_second = p.send_rate_per_second
    if p.ignore_quiet_hours is not None:
        c.ignore_quiet_hours = p.ignore_quiet_hours


@router.get("", response_model=list[CampaignOut])
async def list_campaigns(
    organization_id: uuid.UUID | None = Query(None),
    status: str | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> list[BroadcastCampaign]:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    q = select(BroadcastCampaign).where(BroadcastCampaign.organization_id == org_id)
    if status:
        q = q.where(BroadcastCampaign.status == status)
    return list((await db.execute(q.order_by(BroadcastCampaign.created_at.desc()).limit(200))).scalars().all())


@router.post("", response_model=CampaignOut, status_code=201)
async def create_campaign(
    payload: CampaignIn,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> BroadcastCampaign:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db, required_roles=EDITORS)
    cfg = await get_messaging_settings(db, org_id)
    c = BroadcastCampaign(organization_id=org_id, name=payload.name or "Untitled campaign", status=CampaignStatus.DRAFT,
                          audience_filter={}, variable_mapping={}, reply_handling=cfg.default_reply_handling,
                          created_by=current_user.id)
    db.add(c)
    await _apply(db, c, payload)
    await db.commit()
    await db.refresh(c)
    return c


@router.get("/{campaign_id}", response_model=CampaignOut)
async def get_campaign(campaign_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                       db: AsyncSession = Depends(get_db_session)) -> BroadcastCampaign:
    return await _get(db, campaign_id, current_user)


@router.patch("/{campaign_id}", response_model=CampaignOut)
async def update_campaign(campaign_id: uuid.UUID, payload: CampaignIn,
                          current_user: User = Depends(require_authenticated),
                          db: AsyncSession = Depends(get_db_session)) -> BroadcastCampaign:
    c = await _get(db, campaign_id, current_user, EDITORS)
    if c.status != CampaignStatus.DRAFT:
        raise BadRequestException("Only drafts can be edited. Duplicate the campaign to change it.")
    await _apply(db, c, payload)
    await db.commit()
    await db.refresh(c)
    return c


@router.delete("/{campaign_id}", status_code=204)
async def delete_campaign(campaign_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                          db: AsyncSession = Depends(get_db_session)) -> Response:
    c = await _get(db, campaign_id, current_user, EDITORS)
    if c.status not in (CampaignStatus.DRAFT, CampaignStatus.CANCELLED):
        raise BadRequestException("Only drafts or cancelled campaigns can be deleted.")
    await db.delete(c)
    await db.commit()
    return Response(status_code=204)


@router.post("/{campaign_id}/duplicate", response_model=CampaignOut, status_code=201)
async def duplicate_campaign(campaign_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                             db: AsyncSession = Depends(get_db_session)) -> BroadcastCampaign:
    src = await _get(db, campaign_id, current_user, EDITORS)
    c = BroadcastCampaign(
        organization_id=src.organization_id, name=f"{src.name} (copy)"[:255], description=src.description,
        status=CampaignStatus.DRAFT, audience_filter=src.audience_filter, template_snapshot=src.template_snapshot,
        variable_mapping=src.variable_mapping, header_media=src.header_media, reply_handling=src.reply_handling,
        send_rate_per_second=src.send_rate_per_second, ignore_quiet_hours=src.ignore_quiet_hours,
        created_by=current_user.id,
    )
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return c


class AudiencePreviewIn(BaseModel):
    audience_filter: dict[str, Any] = Field(default_factory=dict)


@router.post("/audience/preview")
async def preview_audience(payload: AudiencePreviewIn, organization_id: uuid.UUID | None = Query(None),
                           current_user: User = Depends(require_authenticated),
                           db: AsyncSession = Depends(get_db_session)) -> dict:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    return await audience_summary(db, org_id, payload.audience_filter)


@router.get("/{campaign_id}/preview")
async def preview_message(campaign_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                          db: AsyncSession = Depends(get_db_session)) -> dict:
    """Render the message for a few real recipients and report leads that would miss variables."""
    c = await _get(db, campaign_id, current_user)
    if not c.template_snapshot:
        return {"previews": [], "missing_count": 0}
    from app.services.broadcasts.audience import apply_filter

    leads = (await db.execute(
        apply_filter(select(Lead), c.organization_id, c.audience_filter).where(Lead.marketing_opt_out_at.is_(None)).limit(500)
    )).scalars().all()
    ctx = RenderContext(business_name=await business_name(db, c.organization_id))
    previews, missing = [], 0
    for lead in leads:
        values = resolve_variables(c.variable_mapping, lead, ctx)
        miss = missing_variables(c.template_snapshot, values)
        missing += bool(miss)
        if len(previews) < 3:
            previews.append({"lead_name": lead.name, "text": render_preview(c.template_snapshot, values), "missing": miss})
    return {"previews": previews, "missing_count": missing, "checked": len(leads)}


class TestSendIn(BaseModel):
    phones: list[str] = Field(default_factory=list, max_length=5)


@router.post("/{campaign_id}/test")
async def test_send(campaign_id: uuid.UUID, payload: TestSendIn, current_user: User = Depends(require_authenticated),
                    db: AsyncSession = Depends(get_db_session)) -> dict:
    c = await _get(db, campaign_id, current_user, EDITORS)
    if not c.template_snapshot:
        raise BadRequestException("Choose a template first.")
    cfg = await get_messaging_settings(db, c.organization_id)
    phones = [p for p in (normalize_phone(x) for x in (payload.phones or cfg.test_recipients)) if p]
    if not phones:
        raise BadRequestException("Add a test number (yours) in Messaging settings or here.")
    client = await WhatsAppClient.for_organization(c.organization_id, db)
    ctx = RenderContext(business_name=await business_name(db, c.organization_id))
    results = []
    for phone in phones[:5]:
        lead = (await db.execute(select(Lead).where(Lead.organization_id == c.organization_id,
                                                    Lead.whatsapp_phone == phone))).scalars().first()
        if lead is None:
            lead = Lead(organization_id=c.organization_id, whatsapp_phone=phone, name="Test", custom_fields={},
                        consent_source="TEST_RECIPIENT", consent_at=utc_now())
            db.add(lead)
            await db.flush()
        from app.services.messaging.sender import get_conversation

        conv = await get_conversation(db, lead)
        try:
            r = await send_template(db, client, lead, conv, c.template_snapshot, c.variable_mapping, c.header_media,
                                    ctx, "BROADCAST_TEST", c.id)
        except ValueError as exc:
            raise BadRequestException(str(exc)) from exc
        results.append({"phone": phone, "ok": r.ok, "error": r.error_title})
    await db.commit()
    return {"results": results}


class LaunchIn(BaseModel):
    scheduled_at: datetime | None = None
    confirm_count: int = Field(..., ge=0, description="Recipient count the user saw; guards against surprises")


@router.post("/{campaign_id}/launch", response_model=CampaignOut)
async def launch(campaign_id: uuid.UUID, payload: LaunchIn, current_user: User = Depends(require_authenticated),
                 db: AsyncSession = Depends(get_db_session)) -> BroadcastCampaign:
    c = await _get(db, campaign_id, current_user, LAUNCHERS)
    if c.status != CampaignStatus.DRAFT:
        raise BadRequestException("This campaign was already launched.")
    if not c.template_snapshot:
        raise BadRequestException("Choose an approved template first.")
    if (c.template_snapshot.get("header_format") or "NONE") in ("IMAGE", "VIDEO", "DOCUMENT") and not c.header_media:
        raise BadRequestException("This template needs an image, video or document header.")
    summary = await audience_summary(db, c.organization_id, c.audience_filter, sample=0)
    if summary["sendable"] == 0:
        raise BadRequestException("No one in this audience can receive marketing messages.")
    if abs(summary["sendable"] - payload.confirm_count) > max(5, summary["sendable"] // 20):
        raise BadRequestException(f"The audience changed: it now has {summary['sendable']} people. Review and confirm again.")
    now = utc_now()
    if payload.scheduled_at and payload.scheduled_at > now + timedelta(minutes=1):
        if payload.scheduled_at > now + timedelta(days=60):
            raise BadRequestException("Schedule within the next 60 days.")
        c.scheduled_at = payload.scheduled_at
    else:
        c.scheduled_at = now
    c.status = CampaignStatus.SCHEDULED
    c.launched_by = current_user.id
    if c.scheduled_at <= now:
        await enqueue_dispatch(db, c)
    await db.commit()
    await db.refresh(c)
    return c


@router.post("/{campaign_id}/pause", response_model=CampaignOut)
async def pause(campaign_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                db: AsyncSession = Depends(get_db_session)) -> BroadcastCampaign:
    c = await _get(db, campaign_id, current_user, EDITORS)
    if c.status not in (CampaignStatus.SENDING, CampaignStatus.SCHEDULED):
        raise BadRequestException("Only sending or scheduled campaigns can be paused.")
    c.status, c.paused_reason = CampaignStatus.PAUSED, "Paused by you"
    await db.commit()
    await db.refresh(c)
    return c


@router.post("/{campaign_id}/resume", response_model=CampaignOut)
async def resume(campaign_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                 db: AsyncSession = Depends(get_db_session)) -> BroadcastCampaign:
    c = await _get(db, campaign_id, current_user, LAUNCHERS)
    if c.status != CampaignStatus.PAUSED:
        raise BadRequestException("This campaign isn't paused.")
    c.status, c.paused_reason = (CampaignStatus.SENDING if c.started_at else CampaignStatus.SCHEDULED), None
    if c.started_at or (c.scheduled_at and c.scheduled_at <= utc_now()):
        await enqueue_dispatch(db, c)
    await db.commit()
    await db.refresh(c)
    return c


@router.post("/{campaign_id}/cancel", response_model=CampaignOut)
async def cancel(campaign_id: uuid.UUID, current_user: User = Depends(require_authenticated),
                 db: AsyncSession = Depends(get_db_session)) -> BroadcastCampaign:
    c = await _get(db, campaign_id, current_user, EDITORS)
    if c.status in (CampaignStatus.COMPLETED, CampaignStatus.CANCELLED):
        raise BadRequestException("This campaign has already finished.")
    c.status, c.completed_at = CampaignStatus.CANCELLED, utc_now()
    await db.commit()
    await db.refresh(c)
    return c


@router.get("/{campaign_id}/recipients")
async def recipients(
    campaign_id: uuid.UUID,
    status: str | None = Query(None),
    format: str | None = Query(None, pattern="^csv$"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> Any:
    c = await _get(db, campaign_id, current_user)
    q = select(BroadcastRecipient, Lead.name).join(Lead, Lead.id == BroadcastRecipient.lead_id).where(
        BroadcastRecipient.campaign_id == c.id
    )
    if status == "REPLIED":
        q = q.where(BroadcastRecipient.replied_at.is_not(None))
    elif status == "FAILED":
        q = q.where(BroadcastRecipient.status.like("FAILED%"))
    elif status:
        q = q.where(BroadcastRecipient.status == status)
    counts = dict((await db.execute(recipient_counts_sql(c.id))).all())

    def row(r: BroadcastRecipient, name: str | None) -> dict:
        return {"id": str(r.id), "lead_id": str(r.lead_id), "name": name, "phone": r.phone, "status": r.status,
                "skip_reason": r.skip_reason, "error_code": r.error_code, "error_title": r.error_title,
                "sent_at": r.sent_at, "delivered_at": r.delivered_at, "read_at": r.read_at, "replied_at": r.replied_at,
                "conversation_id": str(r.conversation_id) if r.conversation_id else None}

    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Name", "Phone", "Status", "Reason", "Sent", "Delivered", "Read", "Replied"])
        for r, name in (await db.execute(q.order_by(BroadcastRecipient.created_at))).all():
            w.writerow([name or "", r.phone, r.status, r.skip_reason or r.error_title or "", r.sent_at or "",
                        r.delivered_at or "", r.read_at or "", r.replied_at or ""])
        return Response(content=buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="campaign-{c.id}.csv"'})
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    rows = (await db.execute(q.order_by(BroadcastRecipient.created_at).limit(limit).offset(offset))).all()
    return {"total": total, "counts": counts, "items": [row(r, n) for r, n in rows]}


# ── AI campaign assistant (§A1.1) ────────────────────────────────────────────


class AssistantIn(BaseModel):
    goal: str = Field(..., min_length=5, max_length=1000)


class AssistantVar(BaseModel):
    key: str = Field(..., description='"body.1", "body.2", "header.1"')
    source: Literal["STATIC", "LEAD_NAME", "LEAD_FIRST_NAME", "INTERESTED_SERVICE", "BUSINESS_NAME", "CUSTOM_FIELD"]
    value: str | None = None
    custom_key: str | None = None
    fallback: str | None = None


class AssistantCustom(BaseModel):
    key: str
    op: Literal["eq", "neq", "contains", "gt", "lt", "exists"]
    value: str | None = None


class AssistantOut(BaseModel):
    name: str
    template_name: str | None = Field(None, description="Exact name of one of the approved templates, or null")
    variables: list[AssistantVar] = Field(default_factory=list)
    tag_ids_any: list[str] = Field(default_factory=list)
    statuses: list[str] = Field(default_factory=list)
    temperatures: list[str] = Field(default_factory=list)
    custom: list[AssistantCustom] = Field(default_factory=list)
    send_time_suggestion: str | None = Field(None, description="Plain-language best time, e.g. 'Friday around 6 PM'")
    template_draft: str | None = Field(None, description="If no approved template fits: a short body to submit to Meta, with {{1}} for the name")
    explanation: str = Field("", description="2-3 short sentences for the business owner")


ASSISTANT_SYSTEM = """You help a small business (agency, restaurant, clinic, salon...) set up a WhatsApp marketing broadcast.
Given their goal, pick the best APPROVED template (by exact name) and fill each of its variables from lead data
(LEAD_FIRST_NAME for greetings, BUSINESS_NAME, CUSTOM_FIELD with custom_key, or STATIC text such as an offer or a date).
Give every variable a sensible fallback (e.g. "there" for names). Choose the audience only from the provided tags,
statuses, temperatures and custom fields; leave filters empty to target everyone. Never invent tag ids or field keys.
If no approved template fits, set template_name null and write template_draft. Keep the explanation plain and short."""


@router.post("/assistant")
async def assistant(payload: AssistantIn, organization_id: uuid.UUID | None = Query(None),
                    current_user: User = Depends(require_authenticated),
                    db: AsyncSession = Depends(get_db_session)) -> dict:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db, required_roles=EDITORS)
    try:
        templates = [t for t in await MetaWhatsAppService.list_templates(org_id, db) if t["status"] == "APPROVED"]
    except Exception:
        templates = []
    tags = (await db.execute(select(Tag.id, Tag.name).where(
        (Tag.organization_id == org_id) | (Tag.organization_id.is_(None)), Tag.is_active.is_(True)).limit(200))).all()
    fields = (await db.execute(select(LeadCustomField.key, LeadCustomField.label, LeadCustomField.field_type)
                               .where(LeadCustomField.organization_id == org_id))).all()
    context = {
        "goal": payload.goal,
        "templates": [{"name": t["name"], "language": t["language"], "category": t["category"],
                       "header_format": t.get("header_format"), "header": t.get("header_text"), "body": t["body_text"]}
                      for t in templates[:40]],
        "tags": [{"id": str(i), "name": n} for i, n in tags],
        "custom_fields": [{"key": k, "label": l, "type": ft} for k, l, ft in fields],
        "statuses": ["NEW", "AI_ENGAGED", "QUALIFYING", "QUALIFIED", "FOLLOW_UP_REQUIRED", "HUMAN_HANDOFF", "CONVERTED"],
        "temperatures": ["HOT", "WARM", "COLD"],
        "today": utc_now().date().isoformat(),
    }
    import json

    try:
        out = await generate_structured(AssistantOut, ASSISTANT_SYSTEM, json.dumps(context, ensure_ascii=False))
    except AIUnavailable as exc:
        raise BadRequestException("The AI assistant isn't available right now. Set up the campaign manually.") from exc
    valid_tags = {str(i) for i, _ in tags}
    valid_fields = {k for k, _, _ in fields}
    tmpl = next((t for t in templates if t["name"] == out.template_name), None)
    mapping: dict[str, dict[str, Any]] = {}
    for v in out.variables:
        if v.source == "CUSTOM_FIELD" and v.custom_key not in valid_fields:
            continue
        item: dict[str, Any] = {"source": v.source, "fallback": v.fallback or ""}
        if v.source == VariableSource.STATIC:
            item["value"] = v.value or ""
        if v.source == VariableSource.CUSTOM_FIELD:
            item["key"] = v.custom_key
        mapping[v.key] = item
    audience = {
        "tag_ids_any": [t for t in out.tag_ids_any if t in valid_tags],
        "statuses": [s for s in out.statuses if s in context["statuses"]],
        "temperatures": [t for t in out.temperatures if t in context["temperatures"]],
        "custom": [c.model_dump() for c in out.custom if c.key in valid_fields],
    }
    return {
        "name": out.name[:255],
        "template": {"name": tmpl["name"], "language": tmpl["language"]} if tmpl else None,
        "variable_mapping": mapping if tmpl else {},
        "audience_filter": {k: v for k, v in audience.items() if v},
        "send_time_suggestion": out.send_time_suggestion,
        "template_draft": out.template_draft if not tmpl else None,
        "explanation": out.explanation,
        "audience": await audience_summary(db, org_id, audience, sample=3),
    }
