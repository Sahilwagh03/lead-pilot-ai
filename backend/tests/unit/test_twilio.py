"""Unit tests for Twilio integration services, signature validation, and messaging."""

import pytest

from app.services.twilio.messaging import TwilioWhatsAppProvider
from app.services.twilio.templates import TwilioTemplateRegistry
from app.services.twilio.webhook import (
    normalize_whatsapp_phone,
    parse_twilio_webhook_data,
)
from app.services.whatsapp.provider import MockWhatsAppProvider


def test_normalize_whatsapp_phone():
    assert normalize_whatsapp_phone("whatsapp:+919876543210") == "+919876543210"
    assert normalize_whatsapp_phone("+14155238886") == "+14155238886"
    assert normalize_whatsapp_phone("  whatsapp:+447123456789  ") == "+447123456789"


def test_parse_twilio_webhook_data():
    form_data = {
        "MessageSid": "SM1234567890abcdef",
        "AccountSid": "AC1234567890abcdef",
        "From": "whatsapp:+919876543210",
        "To": "whatsapp:+14155238886",
        "Body": "Hello, I want to know about your services",
        "ProfileName": "John Doe",
        "WaId": "919876543210",
        "NumMedia": "0",
    }
    parsed = parse_twilio_webhook_data(form_data)
    assert parsed.message_sid == "SM1234567890abcdef"
    assert parsed.account_sid == "AC1234567890abcdef"
    assert parsed.clean_phone == "+919876543210"
    assert parsed.body == "Hello, I want to know about your services"
    assert parsed.profile_name == "John Doe"
    assert parsed.num_media == 0
    assert parsed.media_url is None


def test_parse_twilio_webhook_with_media():
    form_data = {
        "MessageSid": "SMmedia123",
        "AccountSid": "ACtest",
        "From": "whatsapp:+14155552671",
        "To": "whatsapp:+14155238886",
        "Body": "",
        "NumMedia": "1",
        "MediaUrl0": "https://api.twilio.com/media/sample.jpg",
        "MediaContentType0": "image/jpeg",
    }
    parsed = parse_twilio_webhook_data(form_data)
    assert parsed.num_media == 1
    assert parsed.media_url == "https://api.twilio.com/media/sample.jpg"
    assert parsed.media_content_type == "image/jpeg"


def test_twilio_template_registry():
    content_sid = TwilioTemplateRegistry.get_content_sid("lead_followup_reminder")
    assert content_sid.startswith("HX")
    # Raw ContentSid passed directly
    assert TwilioTemplateRegistry.get_content_sid("HX123456") == "HX123456"

    formatted = TwilioTemplateRegistry.format_variables({"1": "Alice", "2": 5000})
    assert formatted == {"1": "Alice", "2": "5000"}


@pytest.mark.asyncio
async def test_twilio_whatsapp_provider_mock():
    provider = TwilioWhatsAppProvider()
    assert provider.mock_mode is True

    # Test send text
    sid = await provider.send_text(to="+919876543210", body="Hello there!")
    assert sid.startswith("SM_mock_")
    assert len(provider.sent_messages) == 1
    assert provider.sent_messages[0]["body"] == "Hello there!"

    # Test send template
    template_sid = await provider.send_template(
        to="+919876543210",
        template_id="lead_followup_reminder",
        variables={"1": "John"},
    )
    assert template_sid.startswith("SM_mock_template_")

    # Test get status
    status = await provider.get_message_status(sid)
    assert status == "delivered"


@pytest.mark.asyncio
async def test_mock_whatsapp_provider():
    mock_p = MockWhatsAppProvider()
    sid = await mock_p.send_text("+1234567890", "Test text")
    assert sid.startswith("SM_mock_")
    assert len(mock_p.sent_messages) == 1
