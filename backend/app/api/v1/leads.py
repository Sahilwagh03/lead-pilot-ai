"""Lead CRM management endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db_session
from app.core.exceptions import NotFoundException
from app.dependencies.auth import ensure_org_record_access, require_authenticated, resolve_org_scope
from app.models.lead import Lead, LeadStatusHistory
from app.models.meeting import LeadMeeting, MeetingStatus
from app.models.tag import TagAssignmentSource
from app.models.user import User
from app.repositories.lead_repository import LeadRepository
from app.repositories.tag_repository import TagRepository
from app.schemas.lead import (
    LeadDetailResponse,
    LeadResponse,
    LeadTimelineItem,
    LeadUpdate,
)
from app.schemas.qualification import LeadQualificationResponse
from app.schemas.tag import LeadTagAssignRequest, TagResponse
from app.services.integrations.google_meet import GoogleMeetService

router = APIRouter(prefix="/leads", tags=["Leads"])


@router.get("", response_model=list[LeadResponse])
async def list_leads(
    status: str | None = Query(None, description="Filter by status"),
    temperature: str | None = Query(None, description="Filter by temperature"),
    assigned_agent_id: uuid.UUID | None = Query(None, description="Filter by assigned agent"),
    search: str | None = Query(None, description="Search by name or phone number"),
    organization_id: uuid.UUID | None = Query(None, description="Filter by organization ID"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[LeadResponse]:
    """List leads with filtering, search, and pagination."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    lead_repo = LeadRepository(session)
    leads, _ = await lead_repo.list_leads_filtered(
        status=status,
        temperature=temperature,
        assigned_agent_id=assigned_agent_id,
        search=search,
        organization_id=org_scope,
        limit=limit,
        offset=offset,
    )
    return [LeadResponse.model_validate(lead) for lead in leads]


@router.get("/{id}", response_model=LeadDetailResponse)
async def get_lead(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> LeadDetailResponse:
    """Get lead details including qualification, assigned tags, and campaign attributions."""
    query = (
        select(Lead)
        .where(Lead.id == id)
        .options(
            selectinload(Lead.qualification),
            selectinload(Lead.tags),
            selectinload(Lead.attributions),
        )
    )
    result = await session.execute(query)
    lead = result.scalars().first()
    if not lead:
        raise NotFoundException("Lead not found")
    await ensure_org_record_access(lead.organization_id, current_user, session)

    tag_repo = TagRepository(session)
    lead_tags = await tag_repo.get_lead_tags(lead.id)
    tag_responses = [TagResponse.model_validate(lt.tag) for lt in lead_tags if lt.tag]

    attr_dicts = [
        {
            "id": str(a.id),
            "source_type": a.source_type,
            "source_id": a.source_id,
            "source_url": a.source_url,
            "source_metadata": a.source_metadata,
            "ctwa_clid": a.ctwa_clid,
            "first_seen_at": a.first_seen_at.isoformat(),
        }
        for a in lead.attributions
    ]

    qual_resp = LeadQualificationResponse.model_validate(lead.qualification) if lead.qualification else None

    return LeadDetailResponse(
        id=lead.id,
        name=lead.name,
        email=lead.email,
        whatsapp_phone=lead.whatsapp_phone,
        whatsapp_contact_id=lead.whatsapp_contact_id,
        instagram_user_id=lead.instagram_user_id,
        instagram_username=lead.instagram_username,
        marketing_opt_out_at=lead.marketing_opt_out_at,
        marketing_opt_out_source=lead.marketing_opt_out_source,
        consent_source=lead.consent_source,
        consent_at=lead.consent_at,
        custom_fields=lead.custom_fields or {},
        source=lead.source,
        current_status=lead.current_status,
        temperature=lead.temperature,
        lead_score=lead.lead_score,
        assigned_agent_id=lead.assigned_agent_id,
        first_contact_at=lead.first_contact_at,
        last_contact_at=lead.last_contact_at,
        last_customer_message_at=lead.last_customer_message_at,
        last_agent_message_at=lead.last_agent_message_at,
        created_at=lead.created_at,
        updated_at=lead.updated_at,
        qualification=qual_resp,
        tags=tag_responses,
        attributions=attr_dicts,
    )


@router.patch("/{id}", response_model=LeadResponse)
async def update_lead(
    id: uuid.UUID,
    payload: LeadUpdate,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> LeadResponse:
    """Update lead status, temperature, assignment or contact information."""
    lead_repo = LeadRepository(session)
    lead = await lead_repo.get_by_id(id)
    if not lead:
        raise NotFoundException("Lead not found")
    await ensure_org_record_access(lead.organization_id, current_user, session)

    if payload.name is not None:
        lead.name = payload.name
    if payload.email is not None:
        lead.email = payload.email
    if payload.temperature is not None:
        lead.temperature = payload.temperature
    if payload.assigned_agent_id is not None:
        lead.assigned_agent_id = payload.assigned_agent_id

    if payload.current_status is not None and payload.current_status != lead.current_status:
        await lead_repo.update_status(
            lead=lead,
            new_status=payload.current_status,
            changed_by=f"USER:{current_user.id}",
            reason=f"Manual update by {current_user.name}",
        )

    await session.commit()
    await session.refresh(lead)
    return LeadResponse.model_validate(lead)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lead(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> None:
    """Delete a lead and its associated conversations, messages, meetings, and qualification data."""
    lead_repo = LeadRepository(session)
    lead = await lead_repo.get_by_id(id)
    if not lead:
        raise NotFoundException("Lead not found")
    await ensure_org_record_access(lead.organization_id, current_user, session)

    scheduled_meetings = (
        await session.execute(
            select(LeadMeeting).where(
                LeadMeeting.lead_id == lead.id,
                LeadMeeting.status == MeetingStatus.SCHEDULED,
            )
        )
    ).scalars().all()
    for meeting in scheduled_meetings:
        await GoogleMeetService.cancel_meeting(meeting, session)

    await session.delete(lead)
    await session.commit()


@router.get("/{id}/timeline", response_model=list[LeadTimelineItem])
async def get_lead_timeline(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[LeadTimelineItem]:
    """Retrieve chronological audit timeline of status changes and communications."""
    items: list[LeadTimelineItem] = []

    # 1. Status history
    hist_query = (
        select(LeadStatusHistory)
        .where(LeadStatusHistory.lead_id == id)
        .order_by(desc(LeadStatusHistory.created_at))
    )
    histories = (await session.execute(hist_query)).scalars().all()
    for h in histories:
        items.append(
            LeadTimelineItem(
                id=h.id,
                type="STATUS_CHANGE",
                title=f"Status changed to {h.new_status}",
                description=h.change_reason or f"Changed from {h.previous_status}",
                actor=h.changed_by,
                timestamp=h.created_at,
            )
        )

    # Sort all events chronologically (newest first)
    items.sort(key=lambda x: x.timestamp, reverse=True)
    return items


@router.get("/{id}/tags", response_model=list[TagResponse])
async def get_lead_tags(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[TagResponse]:
    """List all tags assigned to a lead."""
    tag_repo = TagRepository(session)
    lead_tags = await tag_repo.get_lead_tags(id)
    return [TagResponse.model_validate(lt.tag) for lt in lead_tags if lt.tag]


@router.post("/{id}/tags", status_code=status.HTTP_201_CREATED)
async def assign_tag_to_lead(
    id: uuid.UUID,
    payload: LeadTagAssignRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
):
    """Assign tag to a lead."""
    tag_repo = TagRepository(session)
    tag = await tag_repo.get_by_id(payload.tag_id)
    if not tag:
        raise NotFoundException("Tag not found")

    lead_tag, is_new = await tag_repo.assign_tag(
        lead_id=id,
        tag_id=payload.tag_id,
        assignment_source=TagAssignmentSource.HUMAN,
        assigned_by=current_user.id,
    )
    await session.commit()
    return {"success": True, "created": is_new}


@router.delete("/{id}/tags/{tag_id}", status_code=status.HTTP_200_OK)
async def remove_tag_from_lead(
    id: uuid.UUID,
    tag_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
):
    """Remove tag from a lead."""
    tag_repo = TagRepository(session)
    removed = await tag_repo.remove_tag(lead_id=id, tag_id=tag_id)
    await session.commit()
    return {"success": True, "removed": removed}
