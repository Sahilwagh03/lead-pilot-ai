"""Lead qualification model for progressive requirement capture."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import GUID, TimestampMixin, UUIDMixin


class LeadQualification(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "lead_qualifications"

    lead_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("leads.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    interested_service: Mapped[str | None] = mapped_column(String(128), nullable=True)
    budget_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    budget_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    expected_timeline: Mapped[str | None] = mapped_column(String(64), nullable=True)
    location: Mapped[str | None] = mapped_column(String(128), nullable=True)
    requirements: Mapped[str | None] = mapped_column(Text, nullable=True)
    callback_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    preferred_callback_time: Mapped[str | None] = mapped_column(String(128), nullable=True)
    qualification_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    lead = relationship("Lead", back_populates="qualification")
