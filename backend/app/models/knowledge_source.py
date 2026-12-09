"""KnowledgeSource and KnowledgeDocument models for multi-source knowledge imports."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin, utc_now


class KnowledgeSourceType(str, enum.Enum):
    MANUAL = "MANUAL"
    WEBSITE = "WEBSITE"
    PDF = "PDF"
    DOCX = "DOCX"
    MARKDOWN = "MARKDOWN"
    TEXT = "TEXT"


class KnowledgeExtractionStatus(str, enum.Enum):
    PENDING = "PENDING"
    EXTRACTED = "EXTRACTED"
    APPROVED = "APPROVED"
    FAILED = "FAILED"


class KnowledgeSource(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "knowledge_sources"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    playbook_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("business_playbooks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_type: Mapped[KnowledgeSourceType] = mapped_column(
        Enum(KnowledgeSourceType, name="knowledge_source_type", native_enum=False),
        default=KnowledgeSourceType.MANUAL,
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    file_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    extraction_status: Mapped[KnowledgeExtractionStatus] = mapped_column(
        Enum(KnowledgeExtractionStatus, name="knowledge_extraction_status", native_enum=False),
        default=KnowledgeExtractionStatus.PENDING,
        nullable=False,
        index=True,
    )
    extracted_content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_metadata: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    content_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    __table_args__ = (
        Index("ix_knowledge_sources_org_checksum", "organization_id", "content_checksum"),
    )

    # Relationships
    organization = relationship("Organization")
    documents = relationship("KnowledgeDocument", back_populates="source", cascade="all, delete-orphan")


class KnowledgeDocument(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "knowledge_documents"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    knowledge_source_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("knowledge_sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="GENERAL", nullable=False, index=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    # Relationships
    organization = relationship("Organization")
    source = relationship("KnowledgeSource", back_populates="documents")
