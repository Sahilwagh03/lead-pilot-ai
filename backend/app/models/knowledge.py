"""Knowledge entry model for business information grounding."""

import enum

from sqlalchemy import Boolean, Enum, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDMixin


class KnowledgeCategory(str, enum.Enum):
    BUSINESS_INFO = "BUSINESS_INFO"
    SERVICES = "SERVICES"
    PRICING = "PRICING"
    FAQ = "FAQ"
    PROCESS = "PROCESS"
    POLICIES = "POLICIES"
    CONTACT = "CONTACT"
    OTHER = "OTHER"


class KnowledgeEntry(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "knowledge_entries"

    category: Mapped[KnowledgeCategory] = mapped_column(
        Enum(KnowledgeCategory, name="knowledge_category", native_enum=False),
        default=KnowledgeCategory.BUSINESS_INFO,
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    question: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(8), default="en", nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
