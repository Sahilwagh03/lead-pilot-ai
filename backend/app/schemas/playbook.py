"""Pydantic schemas for the 7 sections of the Versioned Business Playbook."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.business_playbook import PlaybookVersionStatus


class CompanyProfileSchema(BaseModel):
    business_name: str = Field(..., min_length=2, max_length=255)
    industry: str | None = None
    description: str | None = None
    website: str | None = None
    operating_hours: str = "Mon-Sat 10:00 AM - 7:00 PM"
    locations: list[str] = Field(default_factory=list)
    target_customers: str | None = None


class ServicePricingItem(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    description: str | None = None
    starting_price: float | None = None
    currency: str = "INR"
    pricing_conditions: str | None = None
    included_features: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    additional_notes: str | None = None


class PortfolioSampleItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    url: str = Field(..., min_length=8, max_length=1000)
    item_type: str | None = None
    notes: str | None = None


class PortfolioWorkItem(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    service_name: str | None = None
    drive_url: str = Field(..., min_length=8, max_length=1000)
    summary: str | None = None
    highlights: list[str] = Field(default_factory=list)
    items: list[PortfolioSampleItem] = Field(default_factory=list)


class CommunicationConfigSchema(BaseModel):
    assistant_name: str = "AI Assistant"
    tone: str = "professional, warm, and helpful"
    language_preferences: list[str] = Field(default_factory=lambda: ["en", "hi", "hinglish"])
    response_length: str = "concise, 1-3 sentences"
    greeting_style: str = "Friendly and direct"
    communication_restrictions: list[str] = Field(default_factory=list)


class QualificationFieldSchema(BaseModel):
    name: str
    type: str = "TEXT"  # TEXT, NUMBER, CURRENCY, DATE, BOOLEAN, SINGLE_SELECT
    required: bool = True
    prompt: str | None = None
    options: list[str] = Field(default_factory=list)


class QualificationConfigSchema(BaseModel):
    target_fields: list[QualificationFieldSchema] = Field(default_factory=list)
    max_questions_per_message: int = Field(default=1, ge=1, le=3)


class BusinessPolicyItem(BaseModel):
    topic: str
    policy: str


class HandoffConfigSchema(BaseModel):
    triggers: list[str] = Field(default_factory=list)
    handoff_message: str = "I will connect you with a specialist from our team right away."


class PlaybookDraftUpdate(BaseModel):
    company_profile: CompanyProfileSchema | None = None
    services_and_pricing: list[ServicePricingItem] | None = None
    portfolio_items: list[PortfolioWorkItem] | None = None
    communication_config: CommunicationConfigSchema | None = None
    qualification_config: QualificationConfigSchema | None = None
    business_policies: list[BusinessPolicyItem] | None = None
    handoff_config: HandoffConfigSchema | None = None
    additional_knowledge: str | None = None


class PlaybookVersionResponse(BaseModel):
    id: uuid.UUID
    playbook_id: uuid.UUID
    version_number: int
    status: PlaybookVersionStatus
    company_profile: dict[str, Any]
    services_and_pricing: list[dict[str, Any]]
    portfolio_items: list[dict[str, Any]] = Field(default_factory=list)
    communication_config: dict[str, Any]
    qualification_config: dict[str, Any]
    business_policies: list[dict[str, Any]]
    handoff_config: dict[str, Any]
    additional_knowledge: str
    content_hash: str | None = None
    created_at: datetime
    published_at: datetime | None = None
    change_source: str | None = None
    change_summary: str | None = None
    parent_version_id: uuid.UUID | None = None

    model_config = ConfigDict(from_attributes=True)


class PlaybookResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    ai_agent_id: uuid.UUID
    active_version_id: uuid.UUID | None = None
    active_version: PlaybookVersionResponse | None = None
    draft_version: PlaybookVersionResponse | None = None

    model_config = ConfigDict(from_attributes=True)


class ValidationResultResponse(BaseModel):
    is_valid: bool
    errors: list[str]
    warnings: list[str]
