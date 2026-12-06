"""Conversation memory model storing rolling summaries and confirmed customer facts."""

import uuid

from sqlalchemy import ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin


class ConversationMemory(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "conversation_memory"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    important_facts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    last_summarized_message_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)

    # Relationships
    organization = relationship("Organization")
    conversation = relationship("Conversation")
