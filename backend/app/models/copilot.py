"""Copilot session and proposal models."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, UUIDMixin, utc_now


class ProposalStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPLIED = "APPLIED"
    DISCARDED = "DISCARDED"
    SUPERSEDED = "SUPERSEDED"
    CONFLICT = "CONFLICT"


class CopilotSession(Base, UUIDMixin):
    __tablename__ = "copilot_sessions"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Last ~30 messages as JSON list[{role, content}]
    messages: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    # Relationships
    organization = relationship("Organization")
    user = relationship("User")
    proposals = relationship("CopilotProposal", back_populates="session", cascade="all, delete-orphan")


class CopilotProposal(Base, UUIDMixin):
    __tablename__ = "copilot_proposals"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("copilot_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    base_version_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    ops: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    before_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[ProposalStatus] = mapped_column(
        Enum(ProposalStatus, name="proposal_status", native_enum=False),
        default=ProposalStatus.PENDING,
        nullable=False,
        index=True,
    )
    applied_version_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    preview_results: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    warnings: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    organization = relationship("Organization")
    session = relationship("CopilotSession", back_populates="proposals")
    creator = relationship("User", foreign_keys=[created_by])
