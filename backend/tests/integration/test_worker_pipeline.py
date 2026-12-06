"""End-to-end integration tests for WhatsApp message background pipeline and race-condition guards."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs.handlers import handle_whatsapp_message_job
from app.models.campaign import CampaignAttribution
from app.models.conversation import Conversation, ConversationMode
from app.models.lead import Lead, LeadStatus, LeadTemperature
from app.models.message import Message, MessageDirection, SenderType
from app.services.ai.client import GeminiAIClient
from app.services.whatsapp.client import WhatsAppClient
from tests.fixtures.sample_webhooks import (
    SAMPLE_AD_REFERRAL_WEBHOOK,
    SAMPLE_TEXT_MESSAGE_WEBHOOK,
)


@pytest.mark.asyncio
async def test_end_to_end_incoming_message_pipeline(db_session: AsyncSession):
    # Setup mock clients
    mock_ai = GeminiAIClient(mock_mode=True)
    mock_wa = WhatsAppClient(mock_mode=True)

    job_payload = {
        "event_id": "test_event_001",
        "payload": SAMPLE_AD_REFERRAL_WEBHOOK,
    }

    # Execute job
    await handle_whatsapp_message_job(
        session=db_session,
        payload=job_payload,
        ai_client=mock_ai,
        whatsapp_client=mock_wa,
    )

    # 1. Verify Lead was created with META_AD source
    lead_query = select(Lead).where(Lead.whatsapp_phone == "919811122233")
    lead = (await db_session.execute(lead_query)).scalars().first()
    assert lead is not None
    assert lead.name == "Priya Patel"
    assert lead.source.value == "META_AD"
    assert lead.lead_score > 0  # Deterministic score calculated

    # 2. Verify Campaign Attribution recorded
    attr_query = select(CampaignAttribution).where(CampaignAttribution.lead_id == lead.id)
    attr = (await db_session.execute(attr_query)).scalars().first()
    assert attr is not None
    assert attr.source_id == "meta_ad_777888999"
    assert attr.ctwa_clid == "ctwa_click_id_abc123xyz"

    # 3. Verify Messages (both Inbound from Customer and Outbound from AI)
    msg_query = (
        select(Message)
        .join(Conversation)
        .where(Conversation.lead_id == lead.id)
        .order_by(Message.created_at.asc())
    )
    messages = list((await db_session.execute(msg_query)).scalars().all())
    assert len(messages) >= 2

    inbound = messages[0]
    assert inbound.direction == MessageDirection.INBOUND
    assert inbound.sender_type == SenderType.CUSTOMER

    outbound = messages[1]
    assert outbound.direction == MessageDirection.OUTBOUND
    assert outbound.sender_type == SenderType.AI
    assert len(outbound.content) > 0


@pytest.mark.asyncio
async def test_human_active_suppresses_ai_reply(db_session: AsyncSession):
    mock_ai = GeminiAIClient(mock_mode=True)
    mock_wa = WhatsAppClient(mock_mode=True)

    # 1. Pre-create lead and set conversation mode to HUMAN_ACTIVE
    lead = Lead(
        whatsapp_phone="919876543210",
        name="Aarav Sharma",
        current_status=LeadStatus.HUMAN_HANDOFF,
        temperature=LeadTemperature.WARM,
    )
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)

    conv = Conversation(
        lead_id=lead.id,
        channel="WHATSAPP",
        mode=ConversationMode.HUMAN_ACTIVE,  # Human agent is active
    )
    db_session.add(conv)
    await db_session.commit()

    job_payload = {
        "event_id": "test_event_suppressed",
        "payload": SAMPLE_TEXT_MESSAGE_WEBHOOK,
    }

    # Execute incoming message job
    await handle_whatsapp_message_job(
        session=db_session,
        payload=job_payload,
        ai_client=mock_ai,
        whatsapp_client=mock_wa,
    )

    # Verify inbound message is recorded, but NO outbound AI message was sent
    msg_query = select(Message).where(Message.conversation_id == conv.id)
    messages = list((await db_session.execute(msg_query)).scalars().all())
    assert len(messages) == 1
    assert messages[0].direction == MessageDirection.INBOUND
    assert messages[0].sender_type == SenderType.CUSTOMER
