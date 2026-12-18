"""Conversation Memory Service: Manages rolling summaries and confirmed customer facts."""

import json
import uuid
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.models.base import utc_now
from app.models.conversation_memory import ConversationMemory
from app.models.message import Message, MessageDirection


class ConversationMemoryService:
    """Manages persistent conversational memory across extended dialogue turns."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_memory(self, conversation_id: uuid.UUID) -> ConversationMemory | None:
        """Fetch existing memory for a conversation."""
        stmt = select(ConversationMemory).where(ConversationMemory.conversation_id == conversation_id)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_or_create_memory(
        self,
        conversation_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> ConversationMemory:
        """Fetch or initialize a memory record for a conversation."""
        mem = await self.get_memory(conversation_id)
        if not mem:
            mem = ConversationMemory(
                conversation_id=conversation_id,
                organization_id=organization_id,
                summary="",
                important_facts=[],
            )
            self.session.add(mem)
            await self.session.flush()
        return mem

    async def update_memory_incrementally(
        self,
        conversation_id: uuid.UUID,
        organization_id: uuid.UUID,
        ai_client: Any | None = None,
    ) -> ConversationMemory | None:
        """Incrementally update summary and confirmed facts if new messages have accumulated."""
        # 1. Fetch memory record
        mem = await self.get_or_create_memory(conversation_id, organization_id)

        # 2. Query messages in conversation
        msg_stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
        )
        res = await self.session.execute(msg_stmt)
        all_msgs = res.scalars().all()

        if len(all_msgs) < 4:
            # Not enough dialogue to warrant summarization yet
            return mem

        last_id = mem.last_summarized_message_id

        # Check how many messages appeared after last_summarized_message_id
        unsummarized_msgs = []
        found_last = last_id is None
        for m in all_msgs:
            if found_last:
                unsummarized_msgs.append(m)
            elif m.id == last_id:
                found_last = True

        if len(unsummarized_msgs) < 3 and mem.summary:
            # Under threshold for incremental update
            return mem

        # 3. Generate summary
        formatted_dialogue = []
        for m in all_msgs[-12:]:
            role = "Customer" if m.direction == MessageDirection.INBOUND else "AI"
            formatted_dialogue.append(f"{role}: {m.content or ''}")

        dialogue_text = "\n".join(formatted_dialogue)
        prompt = f"""Given this WhatsApp chat history between a Customer and a Business AI Assistant:

{dialogue_text}

Provide:
1. A concise 1-2 sentence rolling summary of the conversation and customer intent.
2. A bullet list of confirmed customer facts (e.g., budget, timeline, preferences, location).

Return JSON:
{{"summary": "...", "confirmed_facts": ["...", "..."]}}
"""

        try:
            if not ai_client or getattr(ai_client, "mock_mode", False):
                # Deterministic summary for mock / test
                new_summary = f"Customer discussed requirements across {len(all_msgs)} messages."
                facts = ["Inquired about pricing and availability"]
            else:
                from pydantic import BaseModel

                class _MemorySummaryOutput(BaseModel):
                    summary: str = ""
                    confirmed_facts: list[str] = []

                provider = ai_client._resolve_provider()
                parsed, _ = await provider.generate_structured(
                    system_instruction="Summarize the sales conversation and extract confirmed customer facts as JSON.",
                    user_prompt=prompt,
                    response_schema=_MemorySummaryOutput,
                    temperature=0.1,
                    max_output_tokens=300,
                )
                new_summary = parsed.summary or mem.summary
                facts = parsed.confirmed_facts or mem.important_facts

            mem.summary = new_summary
            # Merge facts deduplicated
            existing_facts = set(mem.important_facts or [])
            for f in facts:
                if f and len(f) > 2:
                    existing_facts.add(f)
            mem.important_facts = list(existing_facts)
            mem.last_summarized_message_id = all_msgs[-1].id
            mem.updated_at = utc_now()

            await self.session.flush()
            logger.info("Updated conversation memory for conv %s", conversation_id)
            return mem

        except Exception as exc:
            logger.warning("Failed to incrementally update conversation memory: %s", exc)
            return mem
