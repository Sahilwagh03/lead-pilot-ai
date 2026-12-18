"""Pydantic schemas for Dashboard Analytics endpoints."""

import uuid

from pydantic import BaseModel, Field


class DashboardOverviewResponse(BaseModel):
    total_leads: int = 0
    new_leads: int = 0
    qualified_leads: int = 0
    hot_leads: int = 0
    converted_leads: int = 0
    follow_up_required: int = 0
    human_handoffs: int = 0
    conversion_rate: float = 0.0  # (converted_leads / total_leads * 100)
    ai_messages_sent: int = 0
    estimated_ai_cost_usd: float = 0.0


class GroupCount(BaseModel):
    key: str
    count: int
    percentage: float = 0.0


class LeadStatusBreakdownResponse(BaseModel):
    items: list[GroupCount] = Field(default_factory=list)


class LeadSourceBreakdownResponse(BaseModel):
    items: list[GroupCount] = Field(default_factory=list)


class LeadTemperatureBreakdownResponse(BaseModel):
    items: list[GroupCount] = Field(default_factory=list)


class ServiceInterestsBreakdownResponse(BaseModel):
    items: list[GroupCount] = Field(default_factory=list)


class ConversionMetricsResponse(BaseModel):
    total_leads: int
    qualified_leads: int
    converted_leads: int
    qualification_rate: float
    conversion_rate: float
    qualification_to_conversion_rate: float


class AgentPerformanceItem(BaseModel):
    agent_id: uuid.UUID
    agent_name: str
    assigned_leads_count: int
    active_conversations_count: int
    converted_leads_count: int


class AgentPerformanceResponse(BaseModel):
    items: list[AgentPerformanceItem] = Field(default_factory=list)


class AIUsageMetricsResponse(BaseModel):
    total_ai_runs: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_estimated_cost_usd: float = 0.0
    average_latency_seconds: float = 0.0
    model: str
    provider: str = "gemini"


class WhatsAppUsageResponse(BaseModel):
    """Delivered outbound WhatsApp messages. The four categories count only charged ones."""

    marketing: int = 0
    utility: int = 0
    authentication: int = 0
    service: int = 0
    # Not charged: the first 1,000 service messages each month, and anything in a
    # Click-to-WhatsApp free entry point window.
    free_service_tier: int = 0
    free_entry_point: int = 0
