"""Pydantic schemas for structured Gemini AI responses and analysis."""

from decimal import Decimal

from pydantic import BaseModel, Field


class AIAnalysisResult(BaseModel):
    """Structured output expected from Gemini AI conversation engine."""
    reply: str = Field(..., description="Customer-facing reply message in customer's preferred language")
    detected_language: str = Field(default="en", description="Detected language code (en, hi, or hinglish)")
    intent: str = Field(default="medium", description="Customer intent level (high, medium, low, informational)")
    interested_service: str | None = Field(default=None, description="Specific service customer is interested in")
    budget_min: Decimal | None = Field(default=None, description="Minimum stated budget in INR if mentioned")
    budget_max: Decimal | None = Field(default=None, description="Maximum stated budget in INR if mentioned")
    timeline: str | None = Field(default=None, description="Customer's expected timeline (e.g., urgent, 30_days, future)")
    location: str | None = Field(default=None, description="Customer's business or personal location if stated")
    requirements: str | None = Field(default=None, description="Specific requirements or scope stated by customer")
    callback_requested: bool = Field(default=False, description="True if customer explicitly asked for a call back")
    preferred_callback_time: str | None = Field(default=None, description="Time preference for callback if mentioned")
    human_handoff_requested: bool = Field(default=False, description="True if customer asked for a human agent or person")
    meeting_requested: bool = Field(default=False, description="True if customer confirmed a specific meeting/call date and time")
    meeting_datetime_iso: str | None = Field(default=None, description="ISO 8601 datetime with timezone offset (e.g. 2026-12-07T15:00:00+05:30) if customer gave a specific meeting date and time")
    meeting_topic: str | None = Field(default=None, description="Short meeting title/topic if scheduling a meeting")
    attendee_email: str | None = Field(default=None, description="Customer email address if provided for a calendar invite")
    qualification_completed: bool = Field(default=False, description="True if service, budget and timeline have been clarified")
    suggested_tags: list[str] = Field(default_factory=list, description="Recommended tags from approved tag definitions")
    conversation_summary: str = Field(default="", description="Concise 1-2 sentence summary of conversation state")
    confidence: float = Field(default=0.85, ge=0.0, le=1.0, description="Confidence score of AI analysis")
