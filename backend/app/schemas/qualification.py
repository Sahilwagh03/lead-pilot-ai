"""Pydantic schemas for lead qualification data."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class LeadQualificationResponse(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID
    interested_service: str | None = None
    budget_min: Decimal | None = None
    budget_max: Decimal | None = None
    currency: str = "INR"
    expected_timeline: str | None = None
    location: str | None = None
    requirements: str | None = None
    callback_requested: bool = False
    preferred_callback_time: str | None = None
    qualification_completed: bool = False
    confidence_score: float | None = None
    last_analyzed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LeadQualificationUpdate(BaseModel):
    interested_service: str | None = None
    budget_min: Decimal | None = None
    budget_max: Decimal | None = None
    currency: str | None = None
    expected_timeline: str | None = None
    location: str | None = None
    requirements: str | None = None
    callback_requested: bool | None = None
    preferred_callback_time: str | None = None
    qualification_completed: bool | None = None
