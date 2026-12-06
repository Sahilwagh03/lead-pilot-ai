"""Unit tests for PromptCompilerService, RuntimeContextBuilder, and v2 Playbook AI generation."""

import uuid
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.business_playbook import BusinessPlaybookVersion, PlaybookVersionStatus
from app.models.lead import Lead, LeadSource, LeadStatus
from app.models.conversation import Conversation, ConversationMode
from app.models.message import Message, MessageDirection, MessageType, SenderType
from app.services.ai.client import GeminiAIClient
from app.services.ai.context_builder import RuntimeContextBuilder
from app.services.playbook.compiler import PromptCompilerService


def test_prompt_compiler_xml_structure():
    version = BusinessPlaybookVersion(
        playbook_id=uuid.uuid4(),
        version_number=1,
        status=PlaybookVersionStatus.PUBLISHED,
        company_profile={
            "business_name": "Dr. Smile Dental Clinic",
            "industry": "Dentistry",
            "description": "Specialized in painless root canals and cosmetic smile design.",
            "operating_hours": "Mon-Sat 10am-8pm",
            "locations": ["Bandra, Mumbai"],
            "target_customers": "Families and professionals needing dental care",
        },
        services_and_pricing=[
            {
                "name": "Teeth Whitening",
                "description": "1-hour laser whitening procedure",
                "starting_price": 5000,
                "currency": "INR",
                "included_features": ["Scale & Polish", "Shade guide check"],
            }
        ],
        communication_config={
            "assistant_name": "SmileBot",
            "tone": "empathetic, gentle, and concise",
            "response_length": "1-2 sentences",
        },
        qualification_config={
            "target_fields": [
                {"name": "dental_concern", "type": "TEXT", "required": True, "prompt": "What dental concern are you experiencing?"},
                {"name": "preferred_time", "type": "TEXT", "required": True, "prompt": "What day/time suits you?"},
            ],
            "max_questions_per_message": 1,
        },
        business_policies=[
            {"topic": "Appointment Cancellation", "policy": "Please cancel at least 4 hours in advance."}
        ],
        handoff_config={
            "triggers": ["Severe pain emergency", "Customer asks for doctor directly"],
            "handoff_message": "Our clinic front desk will call you within 15 minutes.",
        },
        additional_knowledge="We have free parking available for patients.",
        content_hash="test_hash_smilebot_1",
    )

    compiled = PromptCompilerService.compile_system_prompt(version, allowed_tags=["Dental", "Emergency"])

    # 1. Verify XML tags are properly constructed
    assert "<platform_rules>" in compiled
    assert "<company_overview>" in compiled
    assert "<services_and_pricing>" in compiled
    assert "<qualification_playbook>" in compiled
    assert "<business_policies_and_faqs>" in compiled
    assert "<human_handoff_rules>" in compiled
    assert "<additional_reference_knowledge>" in compiled
    assert "<output_format>" in compiled

    # 2. Verify business specific data injected
    assert "Dr. Smile Dental Clinic" in compiled
    assert "SmileBot" in compiled
    assert "Teeth Whitening" in compiled
    assert "INR 5,000" in compiled
    assert "dental_concern" in compiled
    assert "Appointment Cancellation" in compiled
    assert "free parking" in compiled

    # 3. Test caching
    cached_compiled = PromptCompilerService.compile_system_prompt(version)
    assert cached_compiled == compiled


@pytest.mark.asyncio
async def test_runtime_context_builder(db_session: AsyncSession):
    # 1. Create Lead and Conversation
    lead = Lead(
        whatsapp_phone="919988776655",
        name="Sunita Rao",
        source=LeadSource.ORGANIC_WHATSAPP,
        current_status=LeadStatus.QUALIFYING,
    )
    db_session.add(lead)
    await db_session.flush()

    conv = Conversation(lead_id=lead.id, mode=ConversationMode.AI_ACTIVE)
    db_session.add(conv)
    await db_session.flush()

    # Add historical messages
    m1 = Message(
        conversation_id=conv.id,
        direction=MessageDirection.INBOUND,
        sender_type=SenderType.CUSTOMER,
        message_type=MessageType.TEXT,
        content="Do you provide teeth whitening?",
    )
    m2 = Message(
        conversation_id=conv.id,
        direction=MessageDirection.OUTBOUND,
        sender_type=SenderType.AI,
        message_type=MessageType.TEXT,
        content="Yes, our laser teeth whitening starts at INR 5,000. Have you had whitening before?",
    )
    db_session.add_all([m1, m2])
    await db_session.commit()

    # 2. Build RuntimeContext
    builder = RuntimeContextBuilder(db_session)
    runtime_ctx = await builder.build_runtime_context(
        lead=lead,
        conversation_id=conv.id,
        latest_message="No, this is my first time. Can I book for tomorrow?",
        conversation_summary="Customer inquired about teeth whitening pricing.",
        confirmed_facts=["First time whitening patient"],
    )

    assert runtime_ctx.lead_name == "Sunita Rao"
    assert runtime_ctx.phone == "919988776655"
    assert len(runtime_ctx.history) == 2
    assert runtime_ctx.latest_customer_message == "No, this is my first time. Can I book for tomorrow?"
    assert runtime_ctx.conversation_summary == "Customer inquired about teeth whitening pricing."
    assert "First time whitening patient" in runtime_ctx.confirmed_facts

    # 3. Format user prompt
    prompt = RuntimeContextBuilder.format_user_prompt(runtime_ctx)
    assert "Sunita Rao" in prompt
    assert "Customer inquired about teeth whitening pricing." in prompt
    assert "First time whitening patient" in prompt
    assert "Do you provide teeth whitening?" in prompt


@pytest.mark.asyncio
async def test_gemini_client_generate_with_playbook_mock(db_session: AsyncSession):
    # Setup mock version and context
    version = BusinessPlaybookVersion(
        playbook_id=uuid.uuid4(),
        version_number=1,
        status=PlaybookVersionStatus.PUBLISHED,
        company_profile={"business_name": "Mock Agency"},
        services_and_pricing=[{"name": "Mock Service", "starting_price": 1000}],
        communication_config={"assistant_name": "MockBot"},
        qualification_config={"target_fields": [{"name": "budget"}]},
        business_policies=[],
        handoff_config={"triggers": []},
        additional_knowledge="",
        content_hash="mock_hash_1",
    )

    lead = Lead(whatsapp_phone="919123456789", name="Rahul")
    db_session.add(lead)
    await db_session.flush()

    conv = Conversation(lead_id=lead.id, mode=ConversationMode.AI_ACTIVE)
    db_session.add(conv)
    await db_session.flush()

    builder = RuntimeContextBuilder(db_session)
    runtime_ctx = await builder.build_runtime_context(
        lead=lead,
        conversation_id=conv.id,
        latest_message="How much for your services?",
    )

    # Invoke Gemini AI Client in mock mode
    client = GeminiAIClient(mock_mode=True)
    res, metrics = await client.generate_with_playbook(
        runtime_context=runtime_ctx,
        playbook_version=version,
        allowed_tags=["Website", "Hot Lead"],
    )

    assert res.reply is not None
    assert metrics["latency"] >= 0
