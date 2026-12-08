"""Conversation service managing modes, human takeover, assignment and manual replies."""

import uuid
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestException, NotFoundException
from app.models.base import utc_now
from app.models.conversation import Conversation, ConversationAssignment, ConversationMode
from app.models.lead import LeadStatus
from app.models.message import DeliveryStatus, Message, MessageDirection, MessageType, SenderType
from app.models.user import User
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.lead_repository import LeadRepository
from app.repositories.message_repository import MessageRepository
from app.services.whatsapp.client import WhatsAppClient
from app.services.whatsapp.policy import MessagingPolicyService
from app.services.whatsapp.provider import MetaWhatsAppProvider, WhatsAppProvider, get_whatsapp_provider


class ConversationService:
    """Business logic for human-agent takeover and conversation management."""

    def __init__(
        self,
        session: AsyncSession,
        whatsapp_client: WhatsAppClient | None = None,
        whatsapp_provider: WhatsAppProvider | None = None,
    ):
        self.session = session
        self.conv_repo = ConversationRepository(session)
        self.lead_repo = LeadRepository(session)
        self.msg_repo = MessageRepository(session)
        self._custom_wa_client = whatsapp_client
        self._custom_wa_provider = whatsapp_provider
        self.wa_client = whatsapp_client or WhatsAppClient()
        self.wa_provider = whatsapp_provider or get_whatsapp_provider()

    async def pause_ai(
        self,
        conversation_id: uuid.UUID,
        duration_minutes: int | None = None,
    ) -> Conversation:
        """Pause AI responses on a conversation."""
        conv = await self.conv_repo.get_by_id(conversation_id)
        if not conv:
            raise NotFoundException("Conversation not found")

        paused_until = None
        if duration_minutes:
            paused_until = utc_now() + timedelta(minutes=duration_minutes)

        await self.conv_repo.update_mode(
            conversation=conv,
            new_mode=ConversationMode.AI_PAUSED,
            ai_paused_until=paused_until,
        )
        return conv

    async def resume_ai(self, conversation_id: uuid.UUID) -> Conversation:
        """Resume AI responses on a conversation."""
        conv = await self.conv_repo.get_by_id(conversation_id)
        if not conv:
            raise NotFoundException("Conversation not found")

        await self.conv_repo.update_mode(
            conversation=conv,
            new_mode=ConversationMode.AI_ACTIVE,
            ai_paused_until=None,
        )
        return conv

    async def assign_agent(
        self,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID,
        assigned_by: uuid.UUID | None = None,
    ) -> Conversation:
        """Assign conversation and parent lead to an agent."""
        conv = await self.conv_repo.get_by_id(conversation_id)
        if not conv:
            raise NotFoundException("Conversation not found")

        conv.assigned_agent_id = agent_id

        # Update parent lead's assigned agent as well
        lead = await self.lead_repo.get_by_id(conv.lead_id)
        if lead:
            lead.assigned_agent_id = agent_id

        # Create assignment history record
        assignment = ConversationAssignment(
            conversation_id=conv.id,
            agent_id=agent_id,
            assigned_by=assigned_by,
        )
        self.session.add(assignment)
        await self.session.flush()
        return conv

    async def send_manual_agent_message(
        self,
        conversation_id: uuid.UUID,
        sender: User,
        content: str,
        template_name: str | None = None,
        template_language: str | None = None,
        template_variables: list[str] | None = None,
    ) -> Message:
        """Dispatch manual reply from human agent, enforcing policies and switching to HUMAN_ACTIVE."""
        conv = await self.conv_repo.get_by_id(conversation_id)
        if not conv:
            raise NotFoundException("Conversation not found")

        lead = await self.lead_repo.get_by_id(conv.lead_id)
        if not lead:
            raise NotFoundException("Lead associated with conversation not found")

        # Check messaging window
        within_window = MessagingPolicyService.is_within_service_window(
            conv.customer_service_window_expires_at
        )

        if conv.channel == "INSTAGRAM":
            if not within_window:
                raise BadRequestException(
                    "Outside Instagram 24-hour messaging window."
                )
            if not lead.instagram_user_id:
                raise BadRequestException("Lead is missing Instagram user ID (IGSID).")
            from app.services.instagram.client import InstagramClient

            org_id = lead.organization_id or uuid.UUID("00000000-0000-0000-0000-000000000001")
            ig_client = await InstagramClient.for_organization(org_id, self.session)
            ig_res = await ig_client.send_text_message(
                recipient_igsid=lead.instagram_user_id,
                body=content,
            )
            outbound_sid = ig_res.get("message_id")
            msg_type = MessageType.TEXT
        else:
            if not within_window and not template_name:
                raise BadRequestException(
                    "Outside 24-hour customer service messaging window. "
                    "An approved Meta message template is required to message this customer."
                )

            # Dispatch via configured WhatsApp Provider (Meta org channel or fallback)
            provider = self.wa_provider
            if self._custom_wa_provider is None and isinstance(provider, MetaWhatsAppProvider):
                org_id = lead.organization_id or uuid.UUID("00000000-0000-0000-0000-000000000001")
                org_client = self._custom_wa_client or await WhatsAppClient.for_organization(org_id, self.session)
                provider = MetaWhatsAppProvider(client=org_client)

            outbound_sid = None
            if template_name:
                if isinstance(provider, MetaWhatsAppProvider):
                    outbound_sid = await provider.send_template(
                        to=lead.whatsapp_phone,
                        template_id=template_name,
                        variables=template_variables or [],
                        language_code=template_language or "en_US",
                    )
                else:
                    outbound_sid = await provider.send_template(
                        to=lead.whatsapp_phone,
                        template_id=template_name,
                        variables={str(i + 1): v for i, v in enumerate(template_variables or [])},
                    )
                msg_type = MessageType.TEMPLATE
            else:
                outbound_sid = await provider.send_text(
                    to=lead.whatsapp_phone,
                    body=content,
                )
                msg_type = MessageType.TEXT

        # Automatically switch mode to HUMAN_ACTIVE to prevent AI collisions
        conv.mode = ConversationMode.HUMAN_ACTIVE
        conv.last_message_at = utc_now()
        lead.last_agent_message_at = utc_now()
        lead.last_contact_at = utc_now()

        # Update lead status to HUMAN_HANDOFF if it was automated
        if lead.current_status in [LeadStatus.NEW, LeadStatus.AI_ENGAGED, LeadStatus.QUALIFYING]:
            await self.lead_repo.update_status(
                lead=lead,
                new_status=LeadStatus.HUMAN_HANDOFF,
                changed_by=f"USER:{sender.id}",
                reason="Human agent took control and replied manually",
            )

        # Persist message
        message = await self.msg_repo.create_message(
            conversation_id=conv.id,
            direction=MessageDirection.OUTBOUND,
            sender_type=SenderType.HUMAN_AGENT,
            message_type=msg_type,
            content=content,
            twilio_message_sid=outbound_sid,
            whatsapp_message_id=outbound_sid,
            delivery_status=DeliveryStatus.SENT,
            sent_at=utc_now(),
        )

        await self.session.commit()
        return message
