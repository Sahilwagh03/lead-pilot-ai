"""Pydantic schemas for Meta WhatsApp Cloud API webhooks."""

from typing import Any

from pydantic import BaseModel, Field


class WhatsAppProfile(BaseModel):
    name: str | None = None


class WhatsAppContact(BaseModel):
    wa_id: str
    profile: WhatsAppProfile | None = None


class WhatsAppReferral(BaseModel):
    source_url: str | None = None
    source_type: str | None = "ad"
    source_id: str | None = None
    headline: str | None = None
    body: str | None = None
    media_type: str | None = None
    image_url: str | None = None
    video_url: str | None = None
    thumbnail_url: str | None = None
    ctwa_clid: str | None = None


class WhatsAppText(BaseModel):
    body: str


class WhatsAppMedia(BaseModel):
    id: str | None = None
    mime_type: str | None = None
    sha256: str | None = None
    caption: str | None = None
    filename: str | None = None


class WhatsAppButtonReply(BaseModel):
    id: str
    title: str


class WhatsAppListReply(BaseModel):
    id: str
    title: str
    description: str | None = None


class WhatsAppInteractive(BaseModel):
    type: str
    button_reply: WhatsAppButtonReply | None = None
    list_reply: WhatsAppListReply | None = None


class WhatsAppContext(BaseModel):
    id: str | None = None  # Original message id being replied to
    from_: str | None = Field(None, alias="from")


class WhatsAppIncomingMessage(BaseModel):
    id: str
    from_: str = Field(..., alias="from")
    timestamp: str
    type: str
    text: WhatsAppText | None = None
    image: WhatsAppMedia | None = None
    document: WhatsAppMedia | None = None
    audio: WhatsAppMedia | None = None
    video: WhatsAppMedia | None = None
    interactive: WhatsAppInteractive | None = None
    referral: WhatsAppReferral | None = None
    context: WhatsAppContext | None = None

    model_config = {"populate_by_name": True}


class WhatsAppErrorItem(BaseModel):
    code: int
    title: str
    message: str | None = None
    error_data: dict[str, Any] | None = None


class WhatsAppStatus(BaseModel):
    id: str
    status: str  # sent, delivered, read, failed
    timestamp: str
    recipient_id: str
    conversation: dict[str, Any] | None = None
    pricing: dict[str, Any] | None = None
    errors: list[WhatsAppErrorItem] | None = None


class WhatsAppMetadata(BaseModel):
    display_phone_number: str | None = None
    phone_number_id: str


class WhatsAppValue(BaseModel):
    messaging_product: str = "whatsapp"
    metadata: WhatsAppMetadata
    contacts: list[WhatsAppContact] | None = None
    messages: list[WhatsAppIncomingMessage] | None = None
    statuses: list[WhatsAppStatus] | None = None


class WhatsAppChange(BaseModel):
    field: str
    value: WhatsAppValue


class WhatsAppEntry(BaseModel):
    id: str
    changes: list[WhatsAppChange]


class WhatsAppWebhookPayload(BaseModel):
    object: str
    entry: list[WhatsAppEntry]
