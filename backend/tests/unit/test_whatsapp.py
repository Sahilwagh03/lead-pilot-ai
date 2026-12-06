"""Unit tests for WhatsApp signature verification, webhook parsing, and messaging policy."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

from app.models.message import DeliveryStatus, MessageType
from app.services.whatsapp.coexistence import CoexistenceCapability, CoexistenceService
from app.services.whatsapp.policy import MessagingPolicyService
from app.services.whatsapp.signature import verify_meta_signature
from app.services.whatsapp.webhook_parser import WhatsAppWebhookParser
from tests.fixtures.sample_webhooks import (
    SAMPLE_AD_REFERRAL_WEBHOOK,
    SAMPLE_DELIVERY_STATUS_WEBHOOK,
    SAMPLE_TEXT_MESSAGE_WEBHOOK,
)


def test_meta_signature_verification():
    app_secret = "test_meta_secret_key"
    body = b'{"object": "whatsapp_business_account"}'

    # Compute valid signature
    sig_hash = hmac.new(app_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    valid_header = f"sha256={sig_hash}"

    assert verify_meta_signature(body, valid_header, app_secret=app_secret) is True
    assert verify_meta_signature(body, "sha256=invalidhash123", app_secret=app_secret) is False
    assert verify_meta_signature(body, None, app_secret=app_secret) is False
    assert verify_meta_signature(body, "malformed_without_prefix", app_secret=app_secret) is False


def test_parse_text_message_webhook():
    parsed = WhatsAppWebhookParser.parse_payload(SAMPLE_TEXT_MESSAGE_WEBHOOK)
    messages = parsed["messages"]
    assert len(messages) == 1

    msg = messages[0]
    assert msg.from_phone == "919876543210"
    assert msg.sender_name == "Aarav Sharma"
    assert msg.message_type == MessageType.TEXT
    assert "Namaste, I need a website" in msg.content
    assert msg.referral is None


def test_parse_ad_referral_webhook():
    parsed = WhatsAppWebhookParser.parse_payload(SAMPLE_AD_REFERRAL_WEBHOOK)
    messages = parsed["messages"]
    assert len(messages) == 1

    msg = messages[0]
    assert msg.from_phone == "919811122233"
    assert msg.sender_name == "Priya Patel"
    assert msg.referral is not None
    assert msg.referral["source_id"] == "meta_ad_777888999"
    assert msg.referral["ctwa_clid"] == "ctwa_click_id_abc123xyz"
    assert msg.referral["headline"] == "Grow your business with Google & Meta Ads"


def test_parse_delivery_status_webhook():
    parsed = WhatsAppWebhookParser.parse_payload(SAMPLE_DELIVERY_STATUS_WEBHOOK)
    statuses = parsed["statuses"]
    assert len(statuses) == 1

    st = statuses[0]
    assert st.status_id == "wamid.OUTBOUND_MSG_123"
    assert st.status == DeliveryStatus.DELIVERED
    assert st.recipient_phone == "919876543210"


def test_messaging_policy_windows():
    now = datetime.now(UTC)

    # Standard 24h window
    w24 = MessagingPolicyService.calculate_window_expiry(now, is_click_to_whatsapp=False)
    assert abs((w24 - now).total_seconds() - 24 * 3600) < 10

    # 72h Click-to-WhatsApp window
    w72 = MessagingPolicyService.calculate_window_expiry(now, is_click_to_whatsapp=True)
    assert abs((w72 - now).total_seconds() - 72 * 3600) < 10

    # Within window checks
    future_window = now + timedelta(hours=5)
    past_window = now - timedelta(hours=1)
    assert MessagingPolicyService.is_within_service_window(future_window) is True
    assert MessagingPolicyService.is_within_service_window(past_window) is False
    assert MessagingPolicyService.is_within_service_window(None) is False


def test_coexistence_capability_matrix():
    matrix = CoexistenceService.get_capability_matrix()
    assert CoexistenceCapability.EXISTING_NUMBER_ONBOARDING.value in matrix
    assert CoexistenceCapability.NATIVE_LABEL_SYNC.value in matrix
    assert matrix[CoexistenceCapability.NATIVE_LABEL_SYNC.value]["status"] == "UNSUPPORTED"
    assert matrix[CoexistenceCapability.EXISTING_NUMBER_ONBOARDING.value]["status"] == "SUPPORTED"
