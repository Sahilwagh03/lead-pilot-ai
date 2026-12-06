"""Integration tests for WhatsApp Webhook endpoints."""

import hashlib
import hmac
import json

import pytest
from httpx import AsyncClient

from app.core.config import settings
from tests.fixtures.sample_webhooks import SAMPLE_TEXT_MESSAGE_WEBHOOK


@pytest.mark.asyncio
async def test_webhook_verification_success(client: AsyncClient):
    params = {
        "hub.mode": "subscribe",
        "hub.verify_token": settings.WHATSAPP_VERIFY_TOKEN,
        "hub.challenge": "challenge_code_12345",
    }
    response = await client.get("/webhooks/whatsapp", params=params)
    assert response.status_code == 200
    assert response.text == "challenge_code_12345"


@pytest.mark.asyncio
async def test_webhook_verification_invalid_token(client: AsyncClient):
    params = {
        "hub.mode": "subscribe",
        "hub.verify_token": "wrong_token",
        "hub.challenge": "challenge_code_12345",
    }
    response = await client.get("/webhooks/whatsapp", params=params)
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_webhook_receiving_with_valid_signature(client: AsyncClient):
    payload_bytes = json.dumps(SAMPLE_TEXT_MESSAGE_WEBHOOK).encode("utf-8")
    sig_hash = hmac.new(
        settings.META_APP_SECRET.encode("utf-8"),
        payload_bytes,
        hashlib.sha256,
    ).hexdigest()
    headers = {
        "X-Hub-Signature-256": f"sha256={sig_hash}",
        "Content-Type": "application/json",
    }

    response = await client.post("/webhooks/whatsapp", content=payload_bytes, headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "accepted"
    assert "event_id" in data


@pytest.mark.asyncio
async def test_webhook_receiving_with_invalid_signature(client: AsyncClient):
    payload_bytes = json.dumps(SAMPLE_TEXT_MESSAGE_WEBHOOK).encode("utf-8")
    headers = {
        "X-Hub-Signature-256": "sha256=invalid_hash_signature",
        "Content-Type": "application/json",
    }

    response = await client.post("/webhooks/whatsapp", content=payload_bytes, headers=headers)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_webhook_idempotency_duplicate_prevention(client: AsyncClient):
    payload_bytes = json.dumps(SAMPLE_TEXT_MESSAGE_WEBHOOK).encode("utf-8")
    sig_hash = hmac.new(
        settings.META_APP_SECRET.encode("utf-8"),
        payload_bytes,
        hashlib.sha256,
    ).hexdigest()
    headers = {
        "X-Hub-Signature-256": f"sha256={sig_hash}",
        "Content-Type": "application/json",
    }

    # 1. First delivery
    res1 = await client.post("/webhooks/whatsapp", content=payload_bytes, headers=headers)
    assert res1.status_code == 200
    assert res1.json()["status"] == "accepted"
    assert res1.json().get("duplicate") is not True

    # 2. Duplicate retry delivery from Meta
    res2 = await client.post("/webhooks/whatsapp", content=payload_bytes, headers=headers)
    assert res2.status_code == 200
    assert res2.json()["status"] == "accepted"
    assert res2.json()["duplicate"] is True
