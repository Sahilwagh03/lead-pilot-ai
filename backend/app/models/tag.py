"""Tag and LeadTag models for automatic and manual lead categorization."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, PrimaryKeyConstraint, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, UUIDMixin, utc_now


class TagCategory(str, enum.Enum):
    SERVICE = "SERVICE"
    INTENT = "INTENT"
    BUDGET = "BUDGET"
    TIMELINE = "TIMELINE"
    CUSTOM = "CUSTOM"


class TagAssignmentSource(str, enum.Enum):
    AI = "AI"
    RULE = "RULE"
    HUMAN = "HUMAN"


class Tag(Base, UUIDMixin):
    __tablename__ = "tags"

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    category: Mapped[TagCategory] = mapped_column(
        Enum(TagCategory, name="tag_category", native_enum=False),
        default=TagCategory.CUSTOM,
        nullable=False,
        index=True,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    color: Mapped[str] = mapped_column(String(16), default="#3B82F6", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    lead_tags = relationship("LeadTag", back_populates="tag", cascade="all, delete-orphan")


class LeadTag(Base):
    __tablename__ = "lead_tags"
    __table_args__ = (
        PrimaryKeyConstraint("lead_id", "tag_id"),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("tags.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assignment_source: Mapped[TagAssignmentSource] = mapped_column(
        Enum(TagAssignmentSource, name="tag_assignment_source", native_enum=False),
        default=TagAssignmentSource.AI,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    lead = relationship("Lead", back_populates="tags")
    tag = relationship("Tag", back_populates="lead_tags")
    assigner = relationship("User", foreign_keys=[assigned_by])
