"""Conversation repository for WhatsApp threads, mode switching and activity tracking."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, ConversationMode
from app.repositories.base import BaseRepository


class ConversationRepository(BaseRepository[Conversation]):
    def __init__(self, session: AsyncSession):
        super().__init__(Conversation, session)

    async def get_by_lead_id(self, lead_id: uuid.UUID) -> Conversation | None:
        query = select(Conversation).where(Conversation.lead_id == lead_id)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def get_or_create_by_lead_id(
        self,
        lead_id: uuid.UUID,
        channel: str = "WHATSAPP",
    ) -> tuple[Conversation, bool]:
        conv = await self.get_by_lead_id(lead_id)
        if conv:
            return conv, False

        new_conv = Conversation(
            lead_id=lead_id,
            channel=channel,
            mode=ConversationMode.AI_ACTIVE,
        )
        self.session.add(new_conv)
        await self.session.flush()
        return new_conv, True

    async def update_mode(
        self,
        conversation: Conversation,
        new_mode: ConversationMode,
        ai_paused_until: datetime | None = None,
    ) -> None:
        conversation.mode = new_mode
        conversation.ai_paused_until = ai_paused_until
        await self.session.flush()

    async def list_conversations_filtered(
        self,
        mode: str | None = None,
        assigned_agent_id: uuid.UUID | None = None,
        organization_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[Sequence[Conversation], int]:
        query = select(Conversation)
        if organization_id:
            query = query.where(Conversation.organization_id == organization_id)
        if mode:
            query = query.where(Conversation.mode == mode)
        if assigned_agent_id:
            query = query.where(Conversation.assigned_agent_id == assigned_agent_id)

        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        query = query.order_by(desc(Conversation.last_message_at)).limit(limit).offset(offset)
        result = await self.session.execute(query)
        conversations = result.scalars().all()

        return conversations, total
