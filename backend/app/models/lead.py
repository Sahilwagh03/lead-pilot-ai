"""Lead model, statuses, temperatures and sources."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin, utc_now


class LeadSource(str, enum.Enum):
    META_AD = "META_AD"
    ORGANIC_WHATSAPP = "ORGANIC_WHATSAPP"
    INSTAGRAM_DM = "INSTAGRAM_DM"
    IMPORT = "IMPORT"
    REFERRAL = "REFERRAL"
    MANUAL = "MANUAL"
    UNKNOWN = "UNKNOWN"


class LeadTemperature(str, enum.Enum):
    HOT = "HOT"
    WARM = "WARM"
    COLD = "COLD"
    UNCLASSIFIED = "UNCLASSIFIED"


class LeadStatus(str, enum.Enum):
    NEW = "NEW"
    AI_ENGAGED = "AI_ENGAGED"
    QUALIFYING = "QUALIFYING"
    QUALIFIED = "QUALIFIED"
    FOLLOW_UP_REQUIRED = "FOLLOW_UP_REQUIRED"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"
    CONVERTED = "CONVERTED"
    LOST = "LOST"
    SPAM = "SPAM"


class Lead(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("organization_id", "whatsapp_phone", name="uq_leads_org_whatsapp_phone"),
        UniqueConstraint("organization_id", "instagram_user_id", name="uq_leads_org_instagram_user_id"),
    )

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    whatsapp_phone: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    whatsapp_contact_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    instagram_user_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    instagram_username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Marketing opt-out (STOP keyword, Meta "stopped marketing" error, or an agent). Service replies still allowed.
    marketing_opt_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    marketing_opt_out_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # INBOUND_MESSAGE (messaged us first) or IMPORT_ATTESTED (imported with owner attestation)
    consent_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    custom_fields: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    import_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)

    source: Mapped[LeadSource] = mapped_column(
        Enum(LeadSource, name="lead_source", native_enum=False),
        default=LeadSource.UNKNOWN,
        nullable=False,
    )
    current_status: Mapped[LeadStatus] = mapped_column(
        Enum(LeadStatus, name="lead_status", native_enum=False),
        default=LeadStatus.NEW,
        nullable=False,
        index=True,
    )
    temperature: Mapped[LeadTemperature] = mapped_column(
        Enum(LeadTemperature, name="lead_temperature", native_enum=False),
        default=LeadTemperature.UNCLASSIFIED,
        nullable=False,
        index=True,
    )
    lead_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    assigned_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    first_contact_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    last_contact_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
        index=True,
    )
    last_customer_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_agent_message_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Relationships
    organization = relationship("Organization", back_populates="leads")
    assigned_agent = relationship("User", back_populates="assigned_leads", foreign_keys=[assigned_agent_id])
    conversations = relationship("Conversation", back_populates="lead", cascade="all, delete-orphan")
    tags = relationship("LeadTag", back_populates="lead", cascade="all, delete-orphan")
    qualification = relationship("LeadQualification", back_populates="lead", uselist=False, cascade="all, delete-orphan")
    attributions = relationship("CampaignAttribution", back_populates="lead", cascade="all, delete-orphan")
    status_history = relationship("LeadStatusHistory", back_populates="lead", cascade="all, delete-orphan")


class LeadStatusHistory(Base, UUIDMixin):
    __tablename__ = "lead_status_history"

    lead_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_status: Mapped[str] = mapped_column(String(32), nullable=False)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(64), nullable=False)
    change_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    lead = relationship("Lead", back_populates="status_history")
