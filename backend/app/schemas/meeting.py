"""Pydantic schemas for Google Calendar OAuth integration and Lead Google Meet scheduling."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.meeting import MeetingStatus


class GoogleIntegrationStatusResponse(BaseModel):
    oauth_configured: bool
    connected: bool
    needs_reconnect: bool = False
    last_error: str | None = None
    google_email: str | None = None
    calendar_id: str = "primary"
    redirect_uri: str


class GoogleConnectUrlResponse(BaseModel):
    auth_url: str


class ScheduleMeetingRequest(BaseModel):
    lead_id: uuid.UUID
    title: str = Field(..., min_length=2, max_length=255)
    description: str | None = None
    start_time: datetime
    duration_minutes: int = Field(default=30, ge=10, le=240)
    timezone: str = "Asia/Kolkata"
    attendee_email: EmailStr | None = None
    send_whatsapp_notification: bool = True


class LeadMeetingResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    lead_id: uuid.UUID
    title: str
    description: str | None = None
    start_time: datetime
    end_time: datetime
    timezone: str
    attendee_email: str | None = None
    google_event_id: str | None = None
    meet_link: str | None = None
    status: MeetingStatus
    booked_by: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
