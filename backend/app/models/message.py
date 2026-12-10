"""Message model, direction, sender and delivery status."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, UUIDMixin, utc_now


class MessageDirection(str, enum.Enum):
    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"


class SenderType(str, enum.Enum):
    CUSTOMER = "CUSTOMER"
    AI = "AI"
    HUMAN_AGENT = "HUMAN_AGENT"
    BUSINESS_APP = "BUSINESS_APP"
    SYSTEM = "SYSTEM"
    AUTOMATION = "AUTOMATION"  # broadcast campaigns and follow-up sequences


class MessageType(str, enum.Enum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    DOCUMENT = "DOCUMENT"
    AUDIO = "AUDIO"
    VIDEO = "VIDEO"
    INTERACTIVE = "INTERACTIVE"
    TEMPLATE = "TEMPLATE"
    UNSUPPORTED = "UNSUPPORTED"


class DeliveryStatus(str, enum.Enum):
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    ACCEPTED = "ACCEPTED"
    SENDING = "SENDING"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    READ = "READ"
    FAILED = "FAILED"
    UNDELIVERED = "UNDELIVERED"


class Message(Base, UUIDMixin):
    __tablename__ = "messages"

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    twilio_message_sid: Mapped[str | None] = mapped_column(
        String(128),
        unique=True,
        nullable=True,
        index=True,
    )
    # 512: Instagram message IDs are ~180 chars (see migration 013).
    whatsapp_message_id: Mapped[str | None] = mapped_column(
        String(512),
        unique=True,
        nullable=True,
        index=True,
    )
    direction: Mapped[MessageDirection] = mapped_column(
        Enum(MessageDirection, name="message_direction", native_enum=False),
        nullable=False,
        index=True,
    )
    sender_type: Mapped[SenderType] = mapped_column(
        Enum(SenderType, name="sender_type", native_enum=False),
        nullable=False,
        index=True,
    )
    message_type: Mapped[MessageType] = mapped_column(
        Enum(MessageType, name="message_type", native_enum=False),
        default=MessageType.TEXT,
        nullable=False,
    )
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    media_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    delivery_status: Mapped[DeliveryStatus] = mapped_column(
        Enum(DeliveryStatus, name="delivery_status", native_enum=False),
        default=DeliveryStatus.SENT,
        nullable=False,
        index=True,
    )
    reply_to_message_id: Mapped[str | None] = mapped_column(String(512), nullable=True)

    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    received_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
        index=True,
    )

    # CAMPAIGN | AUTOMATION, with the campaign or enrollment id
    origin_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    origin_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)

    conversation = relationship("Conversation", back_populates="messages")
