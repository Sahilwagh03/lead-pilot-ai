"""End-to-end integration test verifying the complete v2 Business Playbook runtime pipeline."""

import uuid
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.jobs.handlers import handle_whatsapp_message_job
from app.models.business_playbook import PlaybookVersionStatus
from app.models.conversation import Conversation
from app.models.lead import Lead, LeadStatus
from app.models.message import Message, MessageDirection, MessageType, SenderType
from app.repositories.organization_repository import OrganizationRepository
from app.services.ai.client import GeminiAIClient
from app.services.playbook.service import PlaybookService


class MockWhatsAppClient:
    """Mock WhatsApp Client that intercepts outbound dispatch without making real network requests."""

    def __init__(self):
        self.sent_messages: list[dict] = []
        self.read_receipts: list[str] = []

    async def send_text_message(self, to_phone: str, body: str, reply_to_message_id: str | None = None) -> dict:
        msg_id = f"wamid.test.{uuid.uuid4().hex}"
        self.sent_messages.append({
            "to_phone": to_phone,
            "body": body,
            "reply_to": reply_to_message_id,
            "message_id": msg_id,
        })
        return {"messaging_product": "whatsapp", "messages": [{"id": msg_id}]}

    async def mark_message_as_read(self, message_id: str) -> dict:
        self.read_receipts.append(message_id)
        return {"success": True}


@pytest.mark.asyncio
async def test_end_to_end_v2_whatsapp_pipeline(db_session: AsyncSession, monkeypatch):
    # 1. Enable v2 context engine
    monkeypatch.setattr(settings, "AI_CONTEXT_ENGINE", "v2")

    # 2. Setup Organization and publish a custom Playbook
    org_repo = OrganizationRepository(db_session)
    org = await org_repo.create_organization(
        name="Luxe Aesthetics Clinic",
        slug="luxe-aesthetics",
        industry="Cosmetic Dermatology",
    )
    await org_repo.create_channel(
        organization_id=org.id,
        phone_number_id="1372016022671262",  # incoming test channel
        provider="META_CLOUD",
    )

    pb_service = PlaybookService(db_session)
    pb = await pb_service.get_or_initialize_playbook(org.id)
    draft = await pb_service.repo.get_draft_version(pb.id)
    draft.company_profile = {
        "business_name": "Luxe Aesthetics Clinic",
        "industry": "Dermatology",
        "description": "Premium skin treatments and hair restoration.",
    }
    draft.services_and_pricing = [
        {"name": "HydraFacial Glow", "starting_price": 4500, "currency": "INR"},
        {"name": "Laser Hair Reduction", "starting_price": 12000, "currency": "INR"},
    ]
    draft.qualification_config = {
        "target_fields": [
            {"name": "treatment_interest", "type": "TEXT", "required": True},
            {"name": "budget", "type": "CURRENCY", "required": True},
        ],
        "max_questions_per_message": 1,
    }
    draft.additional_knowledge = "Doctor consultations are available by appointment only."
    await pb_service.publish_playbook(org.id)
    await db_session.commit()

    # 3. Simulate Incoming WhatsApp Webhook Payload for that Phone Number ID
    mock_wa = MockWhatsAppClient()
    mock_ai = GeminiAIClient(mock_mode=True)

    test_wamid = f"wamid.inbound.{uuid.uuid4().hex}"
    inbound_payload = {
        "event_id": f"evt_{test_wamid}",
        "payload": {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "1867694584400524",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "metadata": {
                                    "display_phone_number": "15551798304",
                                    "phone_number_id": "1372016022671262",
                                },
                                "contacts": [{"wa_id": "919324235779", "profile": {"name": "Priya Sharma"}}],
                                "messages": [
                                    {
                                        "from": "919324235779",
                                        "id": test_wamid,
                                        "timestamp": "1795326700",
                                        "type": "text",
                                        "text": {"body": "Hi, what is the cost of HydraFacial treatment?"},
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        },
    }

    # 4. Execute Background Job Handler
    await handle_whatsapp_message_job(
        session=db_session,
        payload=inbound_payload,
        ai_client=mock_ai,
        whatsapp_client=mock_wa,
    )

    # 5. Verify Database Records
    # A. Lead created
    lead_res = await db_session.execute(select(Lead).where(Lead.whatsapp_phone == "919324235779"))
    lead = lead_res.scalar_one_or_none()
    assert lead is not None
    assert lead.name == "Priya Sharma"

    # B. Inbound and Outbound Messages persisted
    msg_res = await db_session.execute(
        select(Message).where(Message.whatsapp_message_id == test_wamid)
    )
    inbound_msg = msg_res.scalar_one_or_none()
    assert inbound_msg is not None
    assert inbound_msg.direction == MessageDirection.INBOUND

    # Outbound reply persisted
    outbound_res = await db_session.execute(
        select(Message)
        .where(
            Message.conversation_id == inbound_msg.conversation_id,
            Message.direction == MessageDirection.OUTBOUND,
        )
    )
    outbound_msg = outbound_res.scalar_one_or_none()
    assert outbound_msg is not None
    assert outbound_msg.sender_type == SenderType.AI

    # C. Verify Outbound WhatsApp Dispatch
    assert len(mock_wa.sent_messages) == 1
    sent = mock_wa.sent_messages[0]
    assert sent["to_phone"] == "919324235779"
    assert sent["body"] is not None
    assert len(mock_wa.read_receipts) == 1
    assert mock_wa.read_receipts[0] == test_wamid
