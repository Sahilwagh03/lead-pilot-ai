"""Integration tests for Twilio WhatsApp Webhooks."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.background_job import BackgroundJob
from app.models.conversation import Conversation, ConversationMode
from app.models.lead import Lead
from app.models.message import DeliveryStatus, Message, MessageType


@pytest.mark.asyncio
async def test_twilio_inbound_webhook_success(client: AsyncClient, db_session: AsyncSession):
    form_data = {
        "MessageSid": "SM_test_inbound_001",
        "AccountSid": "AC_mock_account_sid",
        "From": "whatsapp:+919876543210",
        "To": "whatsapp:+14155238886",
        "Body": "Hello LeadFlow, I need marketing help",
        "ProfileName": "Alice Johnson",
        "WaId": "919876543210",
        "NumMedia": "0",
    }

    response = await client.post(
        "/webhooks/twilio/whatsapp",
        data=form_data,
        headers={"X-Twilio-Signature": "mock_valid_signature"},
    )
    assert response.status_code == 200
    assert "text/xml" in response.headers["content-type"] or "application/xml" in response.headers["content-type"]
    assert "<Response></Response>" in response.text

    # Verify lead created
    clean_p = "+919876543210".replace("+", "")
    lead_query = select(Lead).where(Lead.whatsapp_phone == clean_p)
    lead_res = await db_session.execute(lead_query)
    lead = lead_res.scalars().first()
    assert lead is not None
    assert lead.name == "Alice Johnson"

    # Verify message persisted
    msg_query = select(Message).where(Message.twilio_message_sid == "SM_test_inbound_001")
    msg_res = await db_session.execute(msg_query)
    msg = msg_res.scalars().first()
    assert msg is not None
    assert msg.content == "Hello LeadFlow, I need marketing help"
    assert msg.message_type == MessageType.TEXT

    # Verify background job enqueued
    job_query = select(BackgroundJob).where(BackgroundJob.conversation_id == msg.conversation_id)
    job_res = await db_session.execute(job_query)
    job = job_res.scalars().first()
    assert job is not None
    assert job.job_type == "PROCESS_MESSAGE"


@pytest.mark.asyncio
async def test_twilio_inbound_duplicate_prevention(client: AsyncClient, db_session: AsyncSession):
    form_data = {
        "MessageSid": "SM_test_duplicate_001",
        "AccountSid": "AC_mock_account_sid",
        "From": "whatsapp:+919876543211",
        "To": "whatsapp:+14155238886",
        "Body": "First attempt",
        "ProfileName": "Bob",
        "WaId": "919876543211",
        "NumMedia": "0",
    }

    # Send first time
    res1 = await client.post(
        "/webhooks/twilio/whatsapp",
        data=form_data,
        headers={"X-Twilio-Signature": "mock_valid_signature"},
    )
    assert res1.status_code == 200

    # Send duplicate
    res2 = await client.post(
        "/webhooks/twilio/whatsapp",
        data=form_data,
        headers={"X-Twilio-Signature": "mock_valid_signature"},
    )
    assert res2.status_code == 200
    assert "<Response></Response>" in res2.text

    # Verify only 1 message stored
    msg_query = select(Message).where(Message.twilio_message_sid == "SM_test_duplicate_001")
    msg_res = await db_session.execute(msg_query)
    messages = msg_res.scalars().all()
    assert len(messages) == 1


@pytest.mark.asyncio
async def test_twilio_inbound_media_message(client: AsyncClient, db_session: AsyncSession):
    form_data = {
        "MessageSid": "SM_test_media_001",
        "AccountSid": "AC_mock_account_sid",
        "From": "whatsapp:+919876543212",
        "To": "whatsapp:+14155238886",
        "Body": "Check this screenshot",
        "ProfileName": "Charlie",
        "WaId": "919876543212",
        "NumMedia": "1",
        "MediaUrl0": "https://api.twilio.com/mock-image.png",
        "MediaContentType0": "image/png",
    }

    response = await client.post(
        "/webhooks/twilio/whatsapp",
        data=form_data,
        headers={"X-Twilio-Signature": "mock_valid_signature"},
    )
    assert response.status_code == 200

    msg_query = select(Message).where(Message.twilio_message_sid == "SM_test_media_001")
    msg_res = await db_session.execute(msg_query)
    msg = msg_res.scalars().first()
    assert msg is not None
    assert msg.message_type == MessageType.IMAGE
    assert msg.media_metadata is not None
    assert msg.media_metadata["media_url"] == "https://api.twilio.com/mock-image.png"


@pytest.mark.asyncio
async def test_twilio_inbound_human_mode_suppression(client: AsyncClient, db_session: AsyncSession):
    # First create lead & conversation in HUMAN_ACTIVE mode
    lead = Lead(whatsapp_phone="919876543213", name="Dana")
    db_session.add(lead)
    await db_session.flush()

    conv = Conversation(lead_id=lead.id, mode=ConversationMode.HUMAN_ACTIVE)
    db_session.add(conv)
    await db_session.commit()

    form_data = {
        "MessageSid": "SM_test_human_mode_001",
        "AccountSid": "AC_mock_account_sid",
        "From": "whatsapp:+919876543213",
        "To": "whatsapp:+14155238886",
        "Body": "Are you there human agent?",
        "ProfileName": "Dana",
        "WaId": "919876543213",
        "NumMedia": "0",
    }

    response = await client.post(
        "/webhooks/twilio/whatsapp",
        data=form_data,
        headers={"X-Twilio-Signature": "mock_valid_signature"},
    )
    assert response.status_code == 200

    # Verify message saved
    msg_query = select(Message).where(Message.twilio_message_sid == "SM_test_human_mode_001")
    msg_res = await db_session.execute(msg_query)
    msg = msg_res.scalars().first()
    assert msg is not None

    # Verify NO background job was enqueued because human agent is active
    job_query = select(BackgroundJob).where(BackgroundJob.conversation_id == conv.id)
    job_res = await db_session.execute(job_query)
    jobs = job_res.scalars().all()
    assert len(jobs) == 0


@pytest.mark.asyncio
async def test_twilio_delivery_status_callbacks(client: AsyncClient, db_session: AsyncSession):
    # Create lead, conv, and outbound message
    lead = Lead(whatsapp_phone="+919876543214", name="Eve")
    db_session.add(lead)
    await db_session.flush()

    conv = Conversation(lead_id=lead.id, mode=ConversationMode.AI_ACTIVE)
    db_session.add(conv)
    await db_session.flush()

    msg = Message(
        conversation_id=conv.id,
        direction="OUTBOUND",
        sender_type="AI",
        content="Test outbound",
        twilio_message_sid="SM_status_test_001",
        delivery_status=DeliveryStatus.SENT,
    )
    db_session.add(msg)
    await db_session.commit()

    # Post "delivered" callback
    res = await client.post(
        "/webhooks/twilio/status",
        data={"MessageSid": "SM_status_test_001", "MessageStatus": "delivered"},
        headers={"X-Twilio-Signature": "mock_valid_signature"},
    )
    assert res.status_code == 200
    assert res.json()["delivery_status"] == "delivered"

    await db_session.refresh(msg)
    assert msg.delivery_status == DeliveryStatus.DELIVERED

    # Post "read" callback
    res_read = await client.post(
        "/webhooks/twilio/status",
        data={"MessageSid": "SM_status_test_001", "MessageStatus": "read"},
        headers={"X-Twilio-Signature": "mock_valid_signature"},
    )
    assert res_read.status_code == 200

    await db_session.refresh(msg)
    assert msg.delivery_status == DeliveryStatus.READ

    # Delayed "sent" callback should NOT regress status from READ
    res_delayed = await client.post(
        "/webhooks/twilio/status",
        data={"MessageSid": "SM_status_test_001", "MessageStatus": "sent"},
        headers={"X-Twilio-Signature": "mock_valid_signature"},
    )
    assert res_delayed.status_code == 200

    await db_session.refresh(msg)
    assert msg.delivery_status == DeliveryStatus.READ
