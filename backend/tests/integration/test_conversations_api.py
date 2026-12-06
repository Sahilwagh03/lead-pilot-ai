"""Integration tests for shared conversation inbox and agent controls."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.conversation import Conversation, ConversationMode
from app.models.lead import Lead, LeadStatus, LeadTemperature
from app.models.user import User


@pytest.fixture
async def setup_conversation(db_session: AsyncSession):
    lead = Lead(
        whatsapp_phone="919999988888",
        name="Sunita Rao",
        current_status=LeadStatus.AI_ENGAGED,
        temperature=LeadTemperature.WARM,
    )
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)

    conv = Conversation(
        lead_id=lead.id,
        channel="WHATSAPP",
        mode=ConversationMode.AI_ACTIVE,
        customer_service_window_expires_at=datetime.now(UTC) + timedelta(hours=12),
    )
    db_session.add(conv)
    await db_session.commit()
    await db_session.refresh(conv)
    return lead, conv


@pytest.mark.asyncio
async def test_conversation_pause_and_resume_ai(
    client: AsyncClient,
    test_agent_user: User,
    setup_conversation,
):
    lead, conv = setup_conversation
    token = create_access_token(
        subject=str(test_agent_user.id),
        email=test_agent_user.email,
        role=test_agent_user.role.value,
    )
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Pause AI
    pause_res = await client.post(
        f"/api/v1/conversations/{conv.id}/pause-ai",
        json={"duration_minutes": 60},
        headers=headers,
    )
    assert pause_res.status_code == 200
    assert pause_res.json()["mode"] == "AI_PAUSED"

    # 2. Resume AI
    resume_res = await client.post(
        f"/api/v1/conversations/{conv.id}/resume-ai",
        headers=headers,
    )
    assert resume_res.status_code == 200
    assert resume_res.json()["mode"] == "AI_ACTIVE"


@pytest.mark.asyncio
async def test_manual_agent_message_shifts_to_human_active(
    client: AsyncClient,
    test_agent_user: User,
    setup_conversation,
):
    lead, conv = setup_conversation
    token = create_access_token(
        subject=str(test_agent_user.id),
        email=test_agent_user.email,
        role=test_agent_user.role.value,
    )
    headers = {"Authorization": f"Bearer {token}"}

    msg_res = await client.post(
        f"/api/v1/conversations/{conv.id}/messages",
        json={"content": "Hello Sunita, I am your dedicated account manager."},
        headers=headers,
    )
    assert msg_res.status_code == 201
    data = msg_res.json()
    assert data["sender_type"] == "HUMAN_AGENT"
    assert data["direction"] == "OUTBOUND"
    assert "Hello Sunita" in data["content"]

    # Verify conversation mode shifted to HUMAN_ACTIVE
    conv_res = await client.get(f"/api/v1/conversations/{conv.id}", headers=headers)
    assert conv_res.status_code == 200
    assert conv_res.json()["mode"] == "HUMAN_ACTIVE"
