"""Google Calendar / Meet Integration & Lead Meeting Scheduling APIs."""

import uuid
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import NotFoundException
from app.core.logging import logger
from app.dependencies.auth import require_authenticated
from app.models.conversation import Conversation
from app.models.lead import Lead
from app.models.meeting import GoogleCalendarConnection, LeadMeeting
from app.models.message import DeliveryStatus, MessageDirection, MessageType
from app.models.organization import OrganizationRole
from app.models.user import User
from app.repositories.message_repository import MessageRepository
from app.schemas.meeting import (
    GoogleConnectUrlResponse,
    GoogleIntegrationStatusResponse,
    LeadMeetingResponse,
    ScheduleMeetingRequest,
)
from app.services.integrations.google_meet import GoogleMeetService
from app.services.whatsapp.client import WhatsAppClient

integrations_router = APIRouter(prefix="/integrations/google", tags=["Google Meet Integration"])
meetings_router = APIRouter(prefix="/meetings", tags=["Meetings"])


@integrations_router.get("/status", response_model=GoogleIntegrationStatusResponse)
async def get_google_status(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> GoogleIntegrationStatusResponse:
    """Check whether Google Calendar & Meet is connected for the organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    conn = await GoogleMeetService.get_connection(target_org_id, session)
    return GoogleIntegrationStatusResponse(
        oauth_configured=GoogleMeetService.is_oauth_configured(),
        connected=bool(conn),
        needs_reconnect=bool(conn and conn.needs_reconnect),
        last_error=conn.last_error if conn else None,
        google_email=conn.google_email if conn else None,
        calendar_id=conn.calendar_id if conn else "primary",
        redirect_uri=settings.GOOGLE_REDIRECT_URI,
    )


@integrations_router.get("/connect-url", response_model=GoogleConnectUrlResponse)
async def get_google_connect_url(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> GoogleConnectUrlResponse:
    """Generate a Google OAuth2 consent URL for connecting Calendar & Google Meet."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]
    )
    auth_url = GoogleMeetService.build_auth_url(target_org_id, current_user.id)
    return GoogleConnectUrlResponse(auth_url=auth_url)


@integrations_router.get("/callback")
async def google_oauth_callback(
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    """OAuth2 callback from Google; saves tokens and notifies opener popup (or redirects to Settings)."""
    frontend_base = settings.FRONTEND_URL.rstrip("/")
    status_flag = "error"
    if not error and code and state:
        try:
            await GoogleMeetService.handle_oauth_callback(code=code, state=state, session=session)
            status_flag = "connected"
        except Exception as exc:
            logger.error("Google OAuth callback failed: %s", exc)

    redirect_url = f"{frontend_base}/dashboard/settings?tab=integrations&google={status_flag}"
    html_body = f"""<!DOCTYPE html>
<html>
<head><title>Google Calendar Connection</title></head>
<body style="font-family:system-ui,sans-serif;background:#09090b;color:#fafafa;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
  <div style="text-align:center;">
    <p>{"Google Calendar connected! Closing window..." if status_flag == "connected" else "Connection failed. Redirecting..."}</p>
  </div>
  <script>
    (function() {{
      if (window.opener && !window.opener.closed) {{
        window.opener.postMessage({{ type: "GOOGLE_MEET_OAUTH", status: "{status_flag}" }}, "{frontend_base}");
        window.close();
      }} else {{
        window.location.replace("{redirect_url}");
      }}
    }})();
  </script>
</body>
</html>"""
    return HTMLResponse(content=html_body)


@integrations_router.delete("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_google(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Disconnect Google Calendar & Meet for the organization."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN]
    )
    conn = (
        await session.execute(
            select(GoogleCalendarConnection).where(GoogleCalendarConnection.organization_id == target_org_id)
        )
    ).scalar_one_or_none()
    if conn:
        await session.delete(conn)
        await session.commit()


@meetings_router.get("", response_model=list[LeadMeetingResponse])
async def list_meetings(
    lead_id: uuid.UUID | None = Query(None),
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> list[LeadMeetingResponse]:
    """List scheduled Google Meet sessions for the organization (optionally filtered by lead)."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    stmt = (
        select(LeadMeeting)
        .where(LeadMeeting.organization_id == target_org_id)
        .order_by(desc(LeadMeeting.start_time))
    )
    if lead_id:
        stmt = stmt.where(LeadMeeting.lead_id == lead_id)
    rows = (await session.execute(stmt.limit(50))).scalars().all()
    return [LeadMeetingResponse.model_validate(m) for m in rows]


@meetings_router.post("", response_model=LeadMeetingResponse, status_code=status.HTTP_201_CREATED)
async def schedule_meeting(
    payload: ScheduleMeetingRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> LeadMeetingResponse:
    """Create a Google Calendar event with a Google Meet link for a lead and optionally notify them on WhatsApp."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]
    )

    lead = (
        await session.execute(
            select(Lead).where(Lead.id == payload.lead_id, Lead.organization_id == target_org_id)
        )
    ).scalar_one_or_none()
    if not lead:
        raise NotFoundException("Lead not found in this organization")

    meeting = await GoogleMeetService.schedule_meet_for_lead(
        organization_id=target_org_id,
        lead_id=lead.id,
        title=payload.title.strip(),
        start_time=payload.start_time,
        duration_minutes=payload.duration_minutes,
        timezone=payload.timezone,
        session=session,
        description=payload.description,
        attendee_email=str(payload.attendee_email) if payload.attendee_email else None,
        booked_by="HUMAN",
    )

    if payload.send_whatsapp_notification and meeting.meet_link:
        try:
            local_dt = meeting.start_time.astimezone(ZoneInfo(meeting.timezone))
            when_str = local_dt.strftime("%d %b %Y at %I:%M %p")
            wa_body = (
                f"Your meeting *{meeting.title}* is scheduled for *{when_str} ({meeting.timezone})*.\n"
                f"Join Google Meet: {meeting.meet_link}"
            )
            wa = await WhatsAppClient.for_organization(target_org_id, session)
            outbound_res = await wa.send_text_message(to_phone=lead.whatsapp_phone, body=wa_body)
            outbound_wamid = (outbound_res.get("messages") or [{}])[0].get("id")

            conv = (
                await session.execute(select(Conversation).where(Conversation.lead_id == lead.id))
            ).scalar_one_or_none()
            if conv:
                msg_repo = MessageRepository(session)
                await msg_repo.create_message(
                    conversation_id=conv.id,
                    direction=MessageDirection.OUTBOUND,
                    message_type=MessageType.TEXT,
                    content=wa_body,
                    whatsapp_message_id=outbound_wamid,
                    delivery_status=DeliveryStatus.SENT,
                )
        except Exception as exc:
            logger.warning("Meeting %s created, but WhatsApp notification failed: %s", meeting.id, exc)

    try:
        from app.models.notification import NotificationPriority, NotificationType
        from app.services.notifications import NotificationService

        async with session.begin_nested():
            await NotificationService.emit(
                session,
                organization_id=target_org_id,
                type=NotificationType.MEETING_SCHEDULED,
                priority=NotificationPriority.HIGH,
                title="Meeting Scheduled",
                body=f"Meeting scheduled with {lead.name or lead.whatsapp_phone}.",
                recipient_user_ids=[lead.assigned_agent_id] if lead.assigned_agent_id else None,
                entity_type="meeting",
                entity_id=str(meeting.id),
                action_url="/dashboard/meetings",
                metadata={"meeting_id": str(meeting.id), "lead_id": str(lead.id)},
            )
    except Exception as exc:
        logger.warning("In-app notification failed for meeting %s: %s", meeting.id, exc)

    await session.commit()
    await session.refresh(meeting)
    return LeadMeetingResponse.model_validate(meeting)


@meetings_router.post("/{meeting_id}/cancel", response_model=LeadMeetingResponse)
async def cancel_meeting(
    meeting_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> LeadMeetingResponse:
    """Cancel a scheduled Google Meet session."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]
    )
    meeting = (
        await session.execute(
            select(LeadMeeting).where(LeadMeeting.id == meeting_id, LeadMeeting.organization_id == target_org_id)
        )
    ).scalar_one_or_none()
    if not meeting:
        raise NotFoundException("Meeting not found")

    await GoogleMeetService.cancel_meeting(meeting, session)
    try:
        from app.models.notification import NotificationPriority, NotificationType
        from app.services.notifications import NotificationService

        async with session.begin_nested():
            await NotificationService.emit(
                session,
                organization_id=target_org_id,
                type=NotificationType.MEETING_CANCELLED,
                priority=NotificationPriority.NORMAL,
                title="Meeting Cancelled",
                body=f"Meeting '{meeting.title or meeting.id}' was cancelled.",
                entity_type="meeting",
                entity_id=str(meeting.id),
                action_url="/dashboard/meetings",
                metadata={"meeting_id": str(meeting.id)},
            )
    except Exception as exc:
        logger.warning("In-app notification failed for cancelled meeting %s: %s", meeting.id, exc)
    await session.commit()
    await session.refresh(meeting)
    return LeadMeetingResponse.model_validate(meeting)
