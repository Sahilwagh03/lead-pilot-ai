"""Messaging foundations API: workspace messaging settings, media library and marketing opt-out."""

import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.dependencies.auth import ensure_org_record_access, require_authenticated
from app.models.lead import Lead
from app.models.messaging import MediaAsset, media_asset_summary
from app.models.organization import OrganizationRole
from app.models.user import User, UserRole
from app.repositories.organization_repository import OrganizationRepository
from app.services.messaging.media import create_media_asset
from app.services.messaging.opt_out import OptOutSource, clear_opt_out, mark_opted_out
from app.services.messaging.phone import normalize_phone
from app.services.messaging.settings_service import get_messaging_settings

router = APIRouter(prefix="/messaging", tags=["Messaging"])

ADMINS = [OrganizationRole.OWNER, OrganizationRole.ADMIN]
EDITORS = [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# ── Settings ─────────────────────────────────────────────────────────────────


class MessagingSettingsResponse(BaseModel):
    organization_id: uuid.UUID
    timezone: str
    quiet_hours_enabled: bool
    quiet_hours_start: str
    quiet_hours_end: str
    send_rate_per_second: int
    daily_broadcast_cap: int
    marketing_frequency_cap_count: int
    marketing_frequency_cap_days: int
    opt_out_keywords: list[str]
    opt_out_confirmation_text: str
    opt_in_keywords: list[str]
    test_recipients: list[str]
    default_reply_handling: str
    updated_at: datetime

    model_config = {"from_attributes": True}


class MessagingSettingsUpdate(BaseModel):
    timezone: str | None = Field(None, max_length=64)
    quiet_hours_enabled: bool | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    send_rate_per_second: int | None = Field(None, ge=1, le=80)
    daily_broadcast_cap: int | None = Field(None, ge=1, le=1_000_000)
    marketing_frequency_cap_count: int | None = Field(None, ge=1, le=50)
    marketing_frequency_cap_days: int | None = Field(None, ge=1, le=90)
    opt_out_keywords: list[str] | None = Field(None, max_length=20)
    opt_out_confirmation_text: str | None = Field(None, min_length=1, max_length=500)
    opt_in_keywords: list[str] | None = Field(None, max_length=20)
    test_recipients: list[str] | None = Field(None, max_length=10)
    default_reply_handling: str | None = None

    @field_validator("quiet_hours_start", "quiet_hours_end")
    @classmethod
    def _hhmm(cls, v: str | None) -> str | None:
        if v is not None and not _HHMM.match(v):
            raise ValueError("Use 24-hour HH:MM, e.g. 23:00")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is None:
            return v
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown timezone (use an IANA name like Asia/Kolkata)") from exc
        return v

    @field_validator("opt_out_keywords", "opt_in_keywords")
    @classmethod
    def _keywords(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        cleaned = [k.strip().lower() for k in v if k and k.strip()]
        if any(len(k) > 40 for k in cleaned):
            raise ValueError("Keywords must be 40 characters or fewer")
        return list(dict.fromkeys(cleaned))

    @field_validator("test_recipients")
    @classmethod
    def _phones(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        out = []
        for raw in v:
            phone = normalize_phone(raw)
            if not phone:
                raise ValueError(f"Invalid phone number: {raw}")
            out.append(phone)
        return list(dict.fromkeys(out))

    @field_validator("default_reply_handling")
    @classmethod
    def _reply(cls, v: str | None) -> str | None:
        if v is not None and v not in ("AI", "HUMAN", "AI_THEN_HUMAN"):
            raise ValueError("Must be AI, HUMAN or AI_THEN_HUMAN")
        return v


@router.get("/settings", response_model=MessagingSettingsResponse)
async def read_settings(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> MessagingSettingsResponse:
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    record = await get_messaging_settings(db, org_id)
    await db.commit()
    return MessagingSettingsResponse.model_validate(record)


@router.put("/settings", response_model=MessagingSettingsResponse)
async def update_settings(
    payload: MessagingSettingsUpdate,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> MessagingSettingsResponse:
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db, required_roles=ADMINS)
    record = await get_messaging_settings(db, org_id)
    data = payload.model_dump(exclude_unset=True)
    if "opt_out_keywords" in data and not data["opt_out_keywords"]:
        raise BadRequestException("Keep at least one opt-out keyword so customers can unsubscribe.")
    for key, value in data.items():
        setattr(record, key, value)
    await db.commit()
    await db.refresh(record)
    return MessagingSettingsResponse.model_validate(record)


# ── Media library ────────────────────────────────────────────────────────────


@router.post("/media", status_code=status.HTTP_201_CREATED)
async def upload_media(
    file: UploadFile = File(...),
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> dict:
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db, required_roles=EDITORS)
    # Read one byte past the largest allowed size so oversize uploads fail fast.
    from app.core.config import settings

    limit = max(settings.MEDIA_MAX_IMAGE_MB, settings.MEDIA_MAX_VIDEO_MB, settings.MEDIA_MAX_DOCUMENT_MB)
    data = await file.read(limit * 1024 * 1024 + 1)
    if not data:
        raise BadRequestException("The file is empty.")
    asset = await create_media_asset(db, org_id, data, file.filename or "upload", current_user.id)
    await db.commit()
    return media_asset_summary(asset)


@router.get("/media")
async def list_media(
    organization_id: uuid.UUID | None = Query(None),
    kind: str | None = Query(None, pattern="^(IMAGE|VIDEO|DOCUMENT)$"),
    limit: int = Query(60, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict]:
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    query = select(MediaAsset).where(MediaAsset.organization_id == org_id)
    if kind:
        query = query.where(MediaAsset.kind == kind)
    rows = (await db.execute(query.order_by(MediaAsset.created_at.desc()).limit(limit).offset(offset))).scalars()
    return [media_asset_summary(a) for a in rows]


async def _get_asset(db: AsyncSession, asset_id: uuid.UUID, user: User, with_data: bool = False) -> MediaAsset:
    query = select(MediaAsset).where(MediaAsset.id == asset_id)
    if with_data:
        query = query.options(undefer(MediaAsset.data))
    asset = (await db.execute(query)).scalars().first()
    if not asset:
        raise NotFoundException("Media not found")
    await ensure_org_record_access(asset.organization_id, user, db)
    return asset


@router.get("/media/{asset_id}/content")
async def media_content(
    asset_id: uuid.UUID,
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    asset = await _get_asset(db, asset_id, current_user, with_data=True)
    return Response(
        content=asset.data,
        media_type=asset.mime_type,
        headers={
            "Cache-Control": "private, max-age=86400",
            "Content-Disposition": f'inline; filename="{asset.file_name.replace(chr(34), "")}"',
        },
    )


@router.delete("/media/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_media(
    asset_id: uuid.UUID,
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    asset = await _get_asset(db, asset_id, current_user)
    await _resolve_authorized_org_id(asset.organization_id, current_user, db, required_roles=EDITORS)
    # TODO(M4): block deletion while a scheduled/sending campaign or active sequence uses the asset.
    await db.delete(asset)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Marketing opt-out on a lead ──────────────────────────────────────────────


class OptOutUpdate(BaseModel):
    opted_out: bool


@router.put("/leads/{lead_id}/opt-out")
async def set_lead_opt_out(
    lead_id: uuid.UUID,
    payload: OptOutUpdate,
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> dict:
    lead = await db.get(Lead, lead_id)
    if not lead:
        raise NotFoundException("Lead not found")
    await ensure_org_record_access(lead.organization_id, current_user, db)
    if payload.opted_out:
        mark_opted_out(lead, OptOutSource.AGENT)
        from app.services.automations.engine import on_opt_out

        await on_opt_out(db, lead)
    elif lead.marketing_opt_out_at is not None:
        # Re-subscribing someone is a consent decision: owners/admins only.
        if current_user.role != UserRole.ADMIN:
            role = await OrganizationRepository(db).get_user_role(
                organization_id=lead.organization_id, user_id=current_user.id
            )
            if role not in ADMINS:
                raise ForbiddenException("Only owners and admins can re-subscribe a lead.")
        clear_opt_out(lead)
    await db.commit()
    return {
        "lead_id": str(lead.id),
        "marketing_opt_out_at": lead.marketing_opt_out_at.isoformat() if lead.marketing_opt_out_at else None,
        "marketing_opt_out_source": lead.marketing_opt_out_source,
    }


@router.get("/custom-fields")
async def list_custom_fields(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> list[dict]:
    from sqlalchemy import select as _select

    from app.models.messaging import LeadCustomField

    org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    rows = (await db.execute(
        _select(LeadCustomField).where(LeadCustomField.organization_id == org_id).order_by(LeadCustomField.label)
    )).scalars().all()
    return [{"key": f.key, "label": f.label, "field_type": f.field_type} for f in rows]
