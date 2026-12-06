"""Automation settings model for AI, qualification and handoff configurations."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import UUIDMixin, utc_now


class AutomationSetting(Base, UUIDMixin):
    __tablename__ = "automation_settings"

    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    business_timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    default_language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)

    human_handoff_settings: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=lambda: {
            "auto_handoff_on_request": True,
            "auto_handoff_on_low_confidence": True,
            "low_confidence_threshold": 0.4,
            "max_unanswered_questions": 2,
        },
        nullable=False,
    )
    qualification_questions: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=lambda: {
            "required_fields": ["interested_service", "budget", "timeline"],
            "max_questions_per_turn": 1,
            "ask_callback": True,
        },
        nullable=False,
    )
    scoring_thresholds: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=lambda: {
            "hot_min_score": 70,
            "warm_min_score": 40,
            "service_points": 15,
            "budget_points": 20,
            "timeline_points": 15,
            "urgent_timeline_bonus": 20,
            "callback_points": 20,
            "explicit_intent_points": 10,
        },
        nullable=False,
    )
    follow_up_settings: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=lambda: {
            "enabled": False,  # Disabled by default until templates approved
            "inactivity_hours": 24,
            "template_name": "lead_followup_reminder",
        },
        nullable=False,
    )
    business_info: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=lambda: {
            "company_name": "LeadPilot Marketing",
            "business_hours": "09:00 - 18:00 IST",
            "contact_email": "support@leadpilot.com",
            "contact_phone": "+919876543210",
        },
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )
