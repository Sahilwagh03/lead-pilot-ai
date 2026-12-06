"""Pydantic schemas for business and automation settings."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AutomationSettingsResponse(BaseModel):
    id: uuid.UUID
    ai_enabled: bool
    business_timezone: str
    default_language: str
    human_handoff_settings: dict[str, Any]
    qualification_questions: dict[str, Any]
    scoring_thresholds: dict[str, Any]
    follow_up_settings: dict[str, Any]
    business_info: dict[str, Any]
    updated_at: datetime

    model_config = {"from_attributes": True}


class AutomationSettingsUpdate(BaseModel):
    ai_enabled: bool | None = None
    business_timezone: str | None = None
    default_language: str | None = None
    human_handoff_settings: dict[str, Any] | None = None
    qualification_questions: dict[str, Any] | None = None
    scoring_thresholds: dict[str, Any] | None = None
    follow_up_settings: dict[str, Any] | None = None
    business_info: dict[str, Any] | None = None
