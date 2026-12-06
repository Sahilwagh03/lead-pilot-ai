"""AI Agent model representing the virtual assistant profile per organization."""

import uuid

from sqlalchemy import Boolean, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin


class AIAgent(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "ai_agents"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), default="AI Sales Assistant", nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_provider: Mapped[str] = mapped_column(String(64), default="google", nullable=False)
    model_name: Mapped[str] = mapped_column(String(64), default="gemini-3.5-flash-lite", nullable=False)
    default_language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    supported_languages: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["en", "hi", "hinglish"], nullable=False)
    tone: Mapped[str] = mapped_column(String(100), default="professional, warm, and helpful", nullable=False)
    response_length: Mapped[str] = mapped_column(String(64), default="concise, 1-3 sentences", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    organization = relationship("Organization")
    playbooks = relationship("BusinessPlaybook", back_populates="ai_agent", cascade="all, delete-orphan")
