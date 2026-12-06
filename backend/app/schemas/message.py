"""Pydantic schemas for Message history and manual agent dispatch."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.message import DeliveryStatus, MessageDirection, MessageType, SenderType


class MessageSendRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4096)
    template_name: str | None = None  # Optional template override if outside 24h window
    template_language: str | None = None
    template_variables: list[str] | None = None


class MessageResponse(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    whatsapp_message_id: str | None = None
    direction: MessageDirection
    sender_type: SenderType
    message_type: MessageType
    content: str | None = None
    media_metadata: dict[str, Any] | None = None
    delivery_status: DeliveryStatus
    reply_to_message_id: str | None = None
    sent_at: datetime | None = None
    received_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
