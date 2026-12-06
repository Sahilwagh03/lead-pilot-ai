"""End-to-end integration tests for Twilio background worker pipeline and AI processing."""

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs.handlers import handle_twilio_message_job
from app.models.base import utc_now
from app.models.conversation import Conversation, ConversationMode
from app.models.knowledge import KnowledgeCategory, KnowledgeEntry
from app.models.lead import Lead, LeadStatus, LeadTemperature
from app.models.message import DeliveryStatus, Message, MessageDirection, MessageType, SenderType
from app.models.outbound_message import OutboundMessage
from app.models.tag import Tag, TagCategory
from app.schemas.ai import AIAnalysisResult
from app.services.whatsapp.provider import MockWhatsAppProvider


@pytest.mark.asyncio
async def test_twilio_worker_pipeline_e2e(db_session: AsyncSession):
    # 1. Setup Active Tag
    tag = Tag(name="Website Development", category=TagCategory.SERVICE, color="#3B82F6", is_active=True)
    db_session.add(tag)

    # 2. Setup Knowledge Entry
    knowledge = KnowledgeEntry(
        category=KnowledgeCategory.SERVICES,
        title="Custom Web Development",
        question="What website services do you provide?",
        answer="We build high-performance Next.js and FastAPI web applications.",
        content="Pricing starts at $2,000.",
        is_active=True,
    )
    db_session.add(knowledge)

    # 3. Setup Lead & Conversation
    now = utc_now()
    lead = Lead(
        whatsapp_phone="+919876543299",
        name="Alex Smith",
        current_status=LeadStatus.NEW,
        lead_score=0,
    )
    db_session.add(lead)
    await db_session.flush()

    conv = Conversation(
        lead_id=lead.id,
        mode=ConversationMode.AI_ACTIVE,
        customer_service_window_expires_at=now + timedelta(hours=24),
    )
    db_session.add(conv)
    await db_session.flush()

    inbound_msg = Message(
        conversation_id=conv.id,
        direction=MessageDirection.INBOUND,
        sender_type=SenderType.CUSTOMER,
        message_type=MessageType.TEXT,
        content="Hello, I want to build a website for my business. My budget is 5000 USD.",
        twilio_message_sid="SM_inbound_e2e_001",
        delivery_status=DeliveryStatus.DELIVERED,
    )
    db_session.add(inbound_msg)
    await db_session.commit()

    # 4. Mock Gemini AI Client
    mock_ai = MagicMock()
    mock_analysis = AIAnalysisResult(
        reply="We can definitely build a high-performance website for you! Would you like to schedule a call?",
        detected_language="en",
        intent="high",
        interested_service="Website Development",
        budget_min=4000.0,
        budget_max=6000.0,
        timeline="within_30_days",
        callback_requested=False,
        human_handoff_requested=False,
        qualification_completed=True,
        suggested_tags=["Website Development"],
        conversation_summary="Customer wants to build a business website with 5000 USD budget.",
        confidence=0.95,
    )
    mock_metrics = {
        "model": "gemini-2.5-flash",
        "input_tokens": 120,
        "output_tokens": 45,
        "latency": 0.42,
        "status": "SUCCESS",
    }
    mock_ai.generate_reply_and_analysis = AsyncMock(return_value=(mock_analysis, mock_metrics))

    # 5. Mock WhatsApp Provider
    mock_provider = MockWhatsAppProvider()

    # 6. Execute Job Handler
    payload = {
        "conversation_id": str(conv.id),
        "message_id": str(inbound_msg.id),
        "lead_id": str(lead.id),
    }

    await handle_twilio_message_job(
        session=db_session,
        payload=payload,
        ai_client=mock_ai,
        whatsapp_provider=mock_provider,
    )

    # 7. Assertions
    # Verify provider was called
    assert len(mock_provider.sent_messages) == 1
    sent_call = mock_provider.sent_messages[0]
    assert sent_call["to"] == "+919876543299"
    assert "We can definitely build" in sent_call["body"]

    # Verify Outbound Message persisted
    outbound_query = select(OutboundMessage).where(OutboundMessage.conversation_id == conv.id)
    outbound_res = await db_session.execute(outbound_query)
    outbound = outbound_res.scalars().first()
    assert outbound is not None
    assert outbound.recipient == "+919876543299"
    assert outbound.twilio_message_sid == sent_call["sid"]

    # Verify Lead Qualification and Scoring (+15 service, +20 budget, +15 timeline, +20 within 30 days)
    await db_session.refresh(lead)
    assert lead.lead_score >= 50
    assert lead.temperature in [LeadTemperature.HOT, LeadTemperature.WARM]
    assert lead.current_status in [LeadStatus.QUALIFIED, LeadStatus.QUALIFYING]


@pytest.mark.asyncio
async def test_twilio_worker_race_condition_guard(db_session: AsyncSession):
    """If human agent takes over while AI was generating reply, discard AI reply."""
    now = utc_now()
    lead = Lead(whatsapp_phone="+919876543288", name="Sam")
    db_session.add(lead)
    await db_session.flush()

    conv = Conversation(
        lead_id=lead.id,
        mode=ConversationMode.AI_ACTIVE,
        customer_service_window_expires_at=now + timedelta(hours=24),
    )
    db_session.add(conv)
    await db_session.flush()

    inbound_msg = Message(
        conversation_id=conv.id,
        direction=MessageDirection.INBOUND,
        sender_type=SenderType.CUSTOMER,
        content="I need help",
        twilio_message_sid="SM_race_001",
    )
    db_session.add(inbound_msg)
    await db_session.commit()

    # Simulate race condition: During AI execution, conversation shifts to HUMAN_ACTIVE
    mock_ai = MagicMock()
    async def fake_ai_generate(*args, **kwargs):
        # Simulate human agent intervening mid-generation
        conv.mode = ConversationMode.HUMAN_ACTIVE
        await db_session.commit()
        return (
            AIAnalysisResult(
                reply="AI reply that should be discarded",
                detected_language="en",
                intent="medium",
                conversation_summary="Test race",
                confidence=0.8,
            ),
            {"model": "gemini-2.5-flash", "input_tokens": 10, "output_tokens": 10, "latency": 0.1, "status": "SUCCESS"},
        )

    mock_ai.generate_reply_and_analysis = fake_ai_generate
    mock_provider = MockWhatsAppProvider()

    payload = {
        "conversation_id": str(conv.id),
        "message_id": str(inbound_msg.id),
        "lead_id": str(lead.id),
    }

    await handle_twilio_message_job(
        session=db_session,
        payload=payload,
        ai_client=mock_ai,
        whatsapp_provider=mock_provider,
    )

    # Provider should NEVER have sent the AI message
    assert len(mock_provider.sent_messages) == 0


@pytest.mark.asyncio
async def test_twilio_worker_service_window_expired(db_session: AsyncSession):
    """If customer service window is expired, do not send free-form AI reply."""
    now = utc_now()
    lead = Lead(whatsapp_phone="+919876543277", name="Tom")
    db_session.add(lead)
    await db_session.flush()

    # Expired 2 hours ago
    conv = Conversation(
        lead_id=lead.id,
        mode=ConversationMode.AI_ACTIVE,
        customer_service_window_expires_at=now - timedelta(hours=2),
    )
    db_session.add(conv)
    await db_session.flush()

    inbound_msg = Message(
        conversation_id=conv.id,
        direction=MessageDirection.INBOUND,
        sender_type=SenderType.CUSTOMER,
        content="Is anyone there?",
        twilio_message_sid="SM_window_001",
    )
    db_session.add(inbound_msg)
    await db_session.commit()

    mock_ai = MagicMock()
    mock_provider = MockWhatsAppProvider()

    payload = {
        "conversation_id": str(conv.id),
        "message_id": str(inbound_msg.id),
        "lead_id": str(lead.id),
    }

    await handle_twilio_message_job(
        session=db_session,
        payload=payload,
        ai_client=mock_ai,
        whatsapp_provider=mock_provider,
    )

    # Free-form message suppressed due to expired window
    assert len(mock_provider.sent_messages) == 0
