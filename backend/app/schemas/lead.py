"""Pydantic schemas for Lead CRM operations."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.lead import LeadSource, LeadStatus, LeadTemperature
from app.schemas.qualification import LeadQualificationResponse
from app.schemas.tag import TagResponse


class LeadBase(BaseModel):
    name: str | None = None
    email: str | None = None
    whatsapp_phone: str | None = None
    source: LeadSource = LeadSource.UNKNOWN
    current_status: LeadStatus = LeadStatus.NEW
    temperature: LeadTemperature = LeadTemperature.UNCLASSIFIED
    lead_score: int = 0
    assigned_agent_id: uuid.UUID | None = None


class LeadUpdate(BaseModel):
    name: str | None = None
    email: str | None = None
    current_status: LeadStatus | None = None
    temperature: LeadTemperature | None = None
    assigned_agent_id: uuid.UUID | None = None


class LeadResponse(LeadBase):
    id: uuid.UUID
    whatsapp_contact_id: str | None = None
    instagram_user_id: str | None = None
    instagram_username: str | None = None
    marketing_opt_out_at: datetime | None = None
    marketing_opt_out_source: str | None = None
    consent_source: str | None = None
    consent_at: datetime | None = None
    custom_fields: dict[str, Any] = Field(default_factory=dict)
    first_contact_at: datetime
    last_contact_at: datetime
    last_customer_message_at: datetime | None = None
    last_agent_message_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LeadDetailResponse(LeadResponse):
    qualification: LeadQualificationResponse | None = None
    tags: list[TagResponse] = Field(default_factory=list)
    attributions: list[dict[str, Any]] = Field(default_factory=list)


class LeadTimelineItem(BaseModel):
    id: uuid.UUID
    type: str  # STATUS_CHANGE, MESSAGE_IN, MESSAGE_OUT, ASSIGNMENT, TAG_ADDED
    title: str
    description: str | None = None
    actor: str
    timestamp: datetime
    metadata: dict[str, Any] | None = None
