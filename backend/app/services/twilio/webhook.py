"""Twilio webhook payload parsing and normalization."""

from dataclasses import dataclass
from typing import Any


@dataclass
class TwilioInboundMessage:
    """Normalized inbound WhatsApp message payload from Twilio."""

    message_sid: str
    account_sid: str
    from_number: str
    clean_phone: str
    to_number: str
    body: str
    profile_name: str | None = None
    wa_id: str | None = None
    num_media: int = 0
    media_url: str | None = None
    media_content_type: str | None = None
    referral_source: str | None = None
    raw_payload: dict[str, Any] | None = None


def normalize_whatsapp_phone(raw_phone: str) -> str:
    """Strip 'whatsapp:' prefix and clean phone number for database storage."""
    cleaned = raw_phone.strip()
    if cleaned.lower().startswith("whatsapp:"):
        cleaned = cleaned[9:]
    return cleaned.strip()


def parse_twilio_webhook_data(form_data: dict[str, Any]) -> TwilioInboundMessage:
    """Parse and normalize form-encoded webhook payload from Twilio.

    Extracts core messaging parameters, sender details, and optional referral fields.
    """
    from_number = str(form_data.get("From", "")).strip()
    clean_phone = normalize_whatsapp_phone(from_number)

    num_media = 0
    try:
        num_media = int(form_data.get("NumMedia", 0))
    except (ValueError, TypeError):
        num_media = 0

    media_url = form_data.get("MediaUrl0") if num_media > 0 else None
    media_content_type = form_data.get("MediaContentType0") if num_media > 0 else None

    # Meta referral metadata if passed through Twilio
    referral_source = (
        form_data.get("ReferralSourceType")
        or form_data.get("SourceType")
        or form_data.get("referral")
    )

    return TwilioInboundMessage(
        message_sid=str(form_data.get("MessageSid", "")),
        account_sid=str(form_data.get("AccountSid", "")),
        from_number=from_number,
        clean_phone=clean_phone,
        to_number=str(form_data.get("To", "")),
        body=str(form_data.get("Body", "")).strip(),
        profile_name=form_data.get("ProfileName"),
        wa_id=form_data.get("WaId") or clean_phone.replace("+", ""),
        num_media=num_media,
        media_url=media_url,
        media_content_type=media_content_type,
        referral_source=referral_source,
        raw_payload=form_data,
    )
