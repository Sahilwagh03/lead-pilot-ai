"""AI execution metrics model for cost tracking and token observability."""

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import GUID, UUIDMixin, utc_now


class AIRunStatus(str, enum.Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class AIRun(Base, UUIDMixin):
    __tablename__ = "ai_runs"

    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID,
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    input_token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost: Mapped[Decimal] = mapped_column(Numeric(8, 5), default=Decimal("0.0"), nullable=False)
    latency: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[AIRunStatus] = mapped_column(
        Enum(AIRunStatus, name="ai_run_status", native_enum=False),
        default=AIRunStatus.SUCCESS,
        nullable=False,
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
        index=True,
    )
