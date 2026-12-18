"""Pydantic schemas for notifications, push subscriptions, and preferences."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.notification import NotificationPriority, NotificationType


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    type: str
    priority: str
    title: str
    body: str
    entity_type: str | None = None
    entity_id: str | None = None
    action_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict, alias="metadata_json")
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    next_cursor: str | None = None
    unread_count: int


class UnreadCountResponse(BaseModel):
    unread_count: int


class MarkAllReadResponse(BaseModel):
    updated_count: int


class PushSubscriptionKeys(BaseModel):
    p256dh: str = Field(..., min_length=1, max_length=255)
    auth: str = Field(..., min_length=1, max_length=255)


class PushSubscriptionCreate(BaseModel):
    endpoint: str = Field(..., min_length=1, max_length=2048)
    keys: PushSubscriptionKeys
    user_agent: str | None = Field(default=None, max_length=512)
    organization_id: uuid.UUID | None = None


class PushSubscriptionDelete(BaseModel):
    endpoint: str = Field(..., min_length=1, max_length=2048)


class PushSubscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    endpoint: str
    user_agent: str | None = None
    is_active: bool
    last_used_at: datetime | None = None
    created_at: datetime


class QuietHoursConfig(BaseModel):
    enabled: bool = False
    start: str = Field(default="22:00", pattern=r"^\d{2}:\d{2}$")
    end: str = Field(default="08:00", pattern=r"^\d{2}:\d{2}$")
    timezone: str = Field(default="Asia/Kolkata", max_length=64)


class NotificationPreferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    organization_id: uuid.UUID
    user_id: uuid.UUID
    in_app_enabled: bool
    push_enabled: bool
    sound_enabled: bool
    muted_types: list[str]
    quiet_hours: QuietHoursConfig
    updated_at: datetime


class NotificationPreferenceUpdate(BaseModel):
    in_app_enabled: bool | None = None
    push_enabled: bool | None = None
    sound_enabled: bool | None = None
    muted_types: list[NotificationType] | None = None
    quiet_hours: QuietHoursConfig | None = None


class StreamTicketResponse(BaseModel):
    ticket: str
    expires_in_seconds: int


class TestNotificationResponse(BaseModel):
    created_count: int
    notification_id: uuid.UUID | None = None
    priority: str = NotificationPriority.NORMAL.value
