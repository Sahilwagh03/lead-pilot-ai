"""Pydantic schemas for Conversation management."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.conversation import ConversationMode


class ConversationBase(BaseModel):
    channel: str = "WHATSAPP"
    mode: ConversationMode = ConversationMode.AI_ACTIVE


class ConversationResponse(ConversationBase):
    id: uuid.UUID
    lead_id: uuid.UUID
    assigned_agent_id: uuid.UUID | None = None
    last_message_at: datetime | None = None
    last_customer_message_at: datetime | None = None
    customer_service_window_expires_at: datetime | None = None
    ai_paused_until: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversationAssignRequest(BaseModel):
    agent_id: uuid.UUID


class ConversationPauseRequest(BaseModel):
    duration_minutes: int | None = Field(None, ge=1, le=1440, description="Pause duration in minutes. Null for indefinite pause.")
