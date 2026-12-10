"""Phase 3 models: contact imports, broadcast campaigns and follow-up automations."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin


# ── Part C: contact imports ──────────────────────────────────────────────────


class ImportStatus:
    PARSING = "PARSING"
    NEEDS_MAPPING = "NEEDS_MAPPING"
    READY = "READY"
    IMPORTING = "IMPORTING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ContactImport(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "contact_imports"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(8), nullable=False)  # FILE | URL | TEXT
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # What the user calls this list ("Diwali customers"); shown when picking a broadcast audience.
    name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_kind: Mapped[str] = mapped_column(String(8), nullable=False)  # XLSX|CSV|DOCX|PDF|TXT|GSHEET|GDOC
    status: Mapped[str] = mapped_column(String(16), default=ImportStatus.PARSING, nullable=False, index=True)
    headers: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    # Extracted document text waiting for AI extraction; cleared afterwards.
    source_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    column_mapping: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    ai_suggestions: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    default_country_code: Mapped[str] = mapped_column(String(4), default="91", nullable=False)
    duplicate_policy: Mapped[str] = mapped_column(String(24), default="UPDATE_EMPTY_FIELDS", nullable=False)
    tags_to_apply: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    temperature: Mapped[str | None] = mapped_column(String(16), nullable=True)
    consent_confirmed_by: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    consent_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    invalid_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    existing_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    import_tag_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ContactImportRow(Base, UUIDMixin):
    __tablename__ = "contact_import_rows"

    import_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("contact_imports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    raw: Mapped[list[Any]] = mapped_column(JSON, nullable=False)
    normalized: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False, index=True)
    errors: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


# ── Part A: broadcast campaigns ──────────────────────────────────────────────


class CampaignStatus:
    DRAFT = "DRAFT"
    SCHEDULED = "SCHEDULED"
    SENDING = "SENDING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class RecipientStatus:
    PENDING = "PENDING"
    SKIPPED = "SKIPPED"
    SENDING = "SENDING"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    READ = "READ"
    FAILED = "FAILED"
    FAILED_FREQUENCY_CAP = "FAILED_FREQUENCY_CAP"
    FAILED_UNDELIVERABLE = "FAILED_UNDELIVERABLE"


class BroadcastCampaign(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "broadcast_campaigns"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=CampaignStatus.DRAFT, nullable=False, index=True)
    audience_filter: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    template_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    variable_mapping: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    header_media: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    reply_handling: Mapped[str] = mapped_column(String(16), default="AI", nullable=False)
    send_rate_per_second: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ignore_quiet_hours: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    total_recipients: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    skipped_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    delivered_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    read_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    replied_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dispatch_job_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    launched_by: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)


class BroadcastRecipient(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "broadcast_recipients"
    __table_args__ = (UniqueConstraint("campaign_id", "lead_id", name="uq_broadcast_recipient_lead"),)

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("broadcast_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False, index=True)
    lead_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    variables: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default=RecipientStatus.PENDING, nullable=False, index=True)
    skip_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    whatsapp_message_id: Mapped[str | None] = mapped_column(String(512), nullable=True, unique=True, index=True)
    message_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


# ── Part B: follow-up sequences ──────────────────────────────────────────────


class TriggerType:
    NO_REPLY = "NO_REPLY"
    MEETING_BOOKED = "MEETING_BOOKED"
    STATUS_CHANGED = "STATUS_CHANGED"
    MANUAL = "MANUAL"
    CUSTOM_DATE = "CUSTOM_DATE"


class EnrollmentStatus:
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class AutomationSequence(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "automation_sequences"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    trigger_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    trigger_config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    entry_filter: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    exit_rules: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    channels: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["WHATSAPP"], nullable=False)
    ignore_quiet_hours: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enrolled_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancelled_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    replied_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)

    steps = relationship(
        "AutomationStep", order_by="AutomationStep.position", cascade="all, delete-orphan", lazy="selectin"
    )


class AutomationStep(Base, UUIDMixin):
    __tablename__ = "automation_steps"

    sequence_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("automation_sequences.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    delay_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    message_kind: Mapped[str] = mapped_column(String(20), nullable=False)  # TEXT | TEMPLATE | TEXT_OR_TEMPLATE
    text_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    template_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    variable_mapping: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    header_media: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    skip_if_window_closed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AutomationEnrollment(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "automation_enrollments"

    organization_id: Mapped[uuid.UUID] = mapped_column(GUID, nullable=False, index=True)
    sequence_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("automation_sequences.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(GUID, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    meeting_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True, index=True)
    occurrence_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=EnrollmentStatus.ACTIVE, nullable=False, index=True)
    current_position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    armed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    step_job_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
