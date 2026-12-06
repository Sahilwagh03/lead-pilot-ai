"""Outbound message tracking for audit, idempotency, and status callback correlation."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, UUIDMixin, utc_now
from app.models.message import SenderType


class OutboundMessage(Base, UUIDMixin):
    __tablename__ = "outbound_messages"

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
    recipient: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    template_sid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    sender_type: Mapped[SenderType] = mapped_column(
        Enum(SenderType, name="sender_type", native_enum=False),
        default=SenderType.AI,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), default="QUEUED", nullable=False, index=True)
    provider_error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
        index=True,
    )

    conversation = relationship("Conversation")
