"""Business Playbook and Versioned Playbook Snapshot models."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin, utc_now


class PlaybookVersionStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class BusinessPlaybook(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "business_playbooks"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    ai_agent_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("ai_agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        nullable=True,
        index=True,
    )

    # Relationships
    organization = relationship("Organization")
    ai_agent = relationship("AIAgent", back_populates="playbooks")
    versions = relationship(
        "BusinessPlaybookVersion",
        back_populates="playbook",
        cascade="all, delete-orphan",
        order_by="BusinessPlaybookVersion.version_number.desc()",
    )


class BusinessPlaybookVersion(Base, UUIDMixin):
    __tablename__ = "business_playbook_versions"

    playbook_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("business_playbooks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False, index=True)
    status: Mapped[PlaybookVersionStatus] = mapped_column(
        Enum(PlaybookVersionStatus, name="playbook_version_status", native_enum=False),
        default=PlaybookVersionStatus.DRAFT,
        nullable=False,
        index=True,
    )

    # Section A: Company Identity
    company_profile: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "business_name": "",
            "industry": "",
            "description": "",
            "website": "",
            "operating_hours": "Mon-Sat 10:00 AM - 7:00 PM",
            "locations": [],
            "target_customers": "",
        },
        nullable=False,
    )

    # Section B: Products and Services & Pricing Rules
    services_and_pricing: Mapped[list] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )

    # Section B2: Portfolio & Past Work (Drive links, case studies, sample deliverables)
    portfolio_items: Mapped[list] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )

    # Section C: AI Assistant Behavior & Persona
    communication_config: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "assistant_name": "AI Assistant",
            "tone": "professional, warm, and helpful",
            "language_preferences": ["en", "hi", "hinglish"],
            "response_length": "concise, 1-3 sentences",
            "greeting_style": "Friendly and direct",
            "communication_restrictions": [],
        },
        nullable=False,
    )

    # Section D: Qualification Playbook (Configurable Funnel)
    qualification_config: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "target_fields": [
                {"name": "service", "type": "TEXT", "required": True, "prompt": "What service are you looking for?"},
                {"name": "budget", "type": "CURRENCY", "required": True, "prompt": "What is your approximate budget?"},
                {"name": "timeline", "type": "TEXT", "required": True, "prompt": "What is your expected timeline?"},
            ],
            "max_questions_per_message": 1,
        },
        nullable=False,
    )

    # Section E: FAQs and Business Policies
    business_policies: Mapped[list] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )

    # Section F: Handoff Rules & Triggers
    handoff_config: Mapped[dict] = mapped_column(
        JSON,
        default=lambda: {
            "triggers": [
                "Customer explicitly requests human agent or callback",
                "Customer raises a complaint or service issue",
                "Customer requirements cannot be answered from knowledge base",
            ],
            "handoff_message": "I will connect you with a specialist from our team right away.",
        },
        nullable=False,
    )

    # Section G: Additional Knowledge (Markdown / Text scratchpad)
    additional_knowledge: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Compiled prompt artifact & cache hash
    compiled_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_by: Mapped[uuid.UUID | None] = mapped_column(GUID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Version provenance (Part B)
    change_source: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)

    # Relationships
    playbook = relationship("BusinessPlaybook", back_populates="versions")
    creator = relationship("User")
