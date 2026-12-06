"""Conversation context builder for Gemini AI grounding."""

import uuid
from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.lead import Lead
from app.models.message import Message, MessageDirection
from app.models.qualification import LeadQualification
from app.repositories.message_repository import MessageRepository
from app.repositories.qualification_repository import QualificationRepository
from app.repositories.tag_repository import TagRepository


class ConversationContextService:
    """Retrieves and formats rolling conversation context and lead qualification state."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.message_repo = MessageRepository(session)
        self.qual_repo = QualificationRepository(session)
        self.tag_repo = TagRepository(session)

    async def build_context(
        self,
        lead: Lead,
        conversation_id: uuid.UUID,
        max_messages: int = settings.AI_MAX_HISTORY_MESSAGES,
    ) -> dict:
        """Assemble structured context containing history, existing qualification, and tags."""
        messages: Sequence[Message] = await self.message_repo.list_recent_messages(
            conversation_id=conversation_id,
            limit=max_messages,
        )

        formatted_history: list[dict] = []
        for msg in messages:
            role = "user" if msg.direction == MessageDirection.INBOUND else "assistant"
            content = msg.content or "[media/unsupported]"
            formatted_history.append({"role": role, "content": content})

        qual: LeadQualification | None = await self.qual_repo.get_by_lead_id(lead.id)
        lead_tags = await self.tag_repo.get_lead_tags(lead.id)
        tag_names = [lt.tag.name for lt in lead_tags if lt.tag]

        return {
            "lead_name": lead.name or "Customer",
            "phone": lead.whatsapp_phone,
            "source": lead.source.value,
            "current_status": lead.current_status.value,
            "existing_tags": tag_names,
            "qualification": {
                "interested_service": qual.interested_service if qual else None,
                "budget_min": float(qual.budget_min) if qual and qual.budget_min else None,
                "budget_max": float(qual.budget_max) if qual and qual.budget_max else None,
                "timeline": qual.expected_timeline if qual else None,
                "location": qual.location if qual else None,
                "requirements": qual.requirements if qual else None,
                "callback_requested": qual.callback_requested if qual else False,
            },
            "history": formatted_history,
        }
