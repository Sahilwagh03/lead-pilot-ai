"""Runtime Context Builder: Assembles persistent lead state, conversation history, and summaries for Gemini AI."""

import json
import uuid
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.lead import Lead
from app.models.message import Message, MessageDirection
from app.models.qualification import LeadQualification
from app.repositories.message_repository import MessageRepository
from app.repositories.qualification_repository import QualificationRepository
from app.repositories.tag_repository import TagRepository


class RuntimeContext(BaseModel):
    """Strongly typed runtime context passed into the Gemini AI generation engine."""
    organization_id: uuid.UUID
    conversation_id: uuid.UUID
    lead_id: uuid.UUID
    lead_name: str
    # Instagram leads have no phone number; they are identified by username instead.
    phone: str | None = None
    instagram_username: str | None = None
    existing_tags: list[str] = Field(default_factory=list)
    qualification: dict[str, Any] = Field(default_factory=dict)
    conversation_summary: str | None = None
    confirmed_facts: list[str] = Field(default_factory=list)
    history: list[dict[str, str]] = Field(default_factory=list)
    latest_customer_message: str


class RuntimeContextBuilder:
    """Service that compiles persistent lead memory, qualification records, and recent messages."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.msg_repo = MessageRepository(session)
        self.qual_repo = QualificationRepository(session)
        self.tag_repo = TagRepository(session)

    async def build_runtime_context(
        self,
        lead: Lead,
        conversation_id: uuid.UUID,
        latest_message: str,
        max_messages: int = settings.AI_MAX_HISTORY_MESSAGES,
        conversation_summary: str | None = None,
        confirmed_facts: list[str] | None = None,
    ) -> RuntimeContext:
        """Query database and assemble typed RuntimeContext."""
        org_id = lead.organization_id or uuid.UUID("00000000-0000-0000-0000-000000000001")

        # 0. Load persistent conversation memory if not explicitly provided
        if conversation_summary is None or confirmed_facts is None:
            from app.services.ai.memory_service import ConversationMemoryService
            mem_service = ConversationMemoryService(self.session)
            mem = await mem_service.get_memory(conversation_id)
            if mem:
                conversation_summary = conversation_summary or mem.summary
                confirmed_facts = confirmed_facts or list(mem.important_facts)

        # 1. Fetch recent messages
        messages = await self.msg_repo.list_recent_messages(
            conversation_id=conversation_id,
            limit=max_messages,
        )

        formatted_history: list[dict[str, str]] = []
        for msg in messages:
            role = "user" if msg.direction == MessageDirection.INBOUND else "assistant"
            content = msg.content or "[media/attachment]"
            formatted_history.append({"role": role, "content": content})

        # 2. Fetch qualification state
        qual: LeadQualification | None = await self.qual_repo.get_by_lead_id(lead.id)
        qual_dict = {
            "interested_service": qual.interested_service if qual else None,
            "budget_min": float(qual.budget_min) if qual and qual.budget_min else None,
            "budget_max": float(qual.budget_max) if qual and qual.budget_max else None,
            "timeline": qual.expected_timeline if qual else None,
            "location": qual.location if qual else None,
            "requirements": qual.requirements if qual else None,
            "callback_requested": qual.callback_requested if qual else False,
        }

        # 3. Fetch tags
        lead_tags = await self.tag_repo.get_lead_tags(lead.id)
        tag_names = [lt.tag.name for lt in lead_tags if lt.tag]

        return RuntimeContext(
            organization_id=org_id,
            conversation_id=conversation_id,
            lead_id=lead.id,
            lead_name=lead.name or "Customer",
            phone=lead.whatsapp_phone,
            instagram_username=getattr(lead, "instagram_username", None),
            existing_tags=tag_names,
            qualification=qual_dict,
            conversation_summary=conversation_summary,
            confirmed_facts=confirmed_facts or [],
            history=formatted_history,
            latest_customer_message=latest_message,
        )

    @classmethod
    def format_user_prompt(cls, runtime_context: RuntimeContext) -> str:
        """Format the conversational context and history for the model."""
        history_json = json.dumps(runtime_context.history, ensure_ascii=False)
        qual_json = json.dumps(runtime_context.qualification, ensure_ascii=False)

        summary_block = (
            f"Previous Conversation Summary: {runtime_context.conversation_summary}\n"
            if runtime_context.conversation_summary
            else ""
        )
        facts_block = (
            f"Confirmed Customer Facts: {', '.join(runtime_context.confirmed_facts)}\n"
            if runtime_context.confirmed_facts
            else ""
        )

        from datetime import datetime
        from zoneinfo import ZoneInfo
        from app.core.config import settings

        now_str = datetime.now(ZoneInfo(settings.DEFAULT_TIMEZONE)).strftime("%Y-%m-%d %H:%M %Z (%A)")

        if runtime_context.phone:
            contact = f"Phone: {runtime_context.phone}"
        elif runtime_context.instagram_username:
            contact = f"Instagram: @{runtime_context.instagram_username}"
        else:
            contact = "Contact: unknown"

        return f"""Current Date/Time: {now_str}
Current Customer: {runtime_context.lead_name} ({contact})
Existing Qualification State: {qual_json}
Existing Tags: {runtime_context.existing_tags}
{summary_block}{facts_block}
Recent Message History:
{history_json}

Latest Customer Message:
"{runtime_context.latest_customer_message}"

Generate a natural, helpful, grounded WhatsApp response and qualification analysis strictly following the system guidelines:"""
