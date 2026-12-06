"""Follow-up automation job model for scheduled customer re-engagement."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin


class FollowupStatus(str, enum.Enum):
    PENDING = "PENDING"
    SENT = "SENT"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class FollowupJob(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "followup_jobs"

    lead_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    status: Mapped[FollowupStatus] = mapped_column(
        Enum(FollowupStatus, name="followup_status", native_enum=False),
        default=FollowupStatus.PENDING,
        nullable=False,
        index=True,
    )
    template_name: Mapped[str] = mapped_column(String(128), nullable=False)
    template_variables: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    trigger_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)

    lead = relationship("Lead")
    conversation = relationship("Conversation")
