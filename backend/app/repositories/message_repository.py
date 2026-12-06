"""Message repository for message history and delivery updates."""

import uuid
import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import (
    DeliveryStatus,
    Message,
    MessageDirection,
    MessageType,
    SenderType,
)
from app.repositories.base import BaseRepository


class MessageRepository(BaseRepository[Message]):
    def __init__(self, session: AsyncSession):
        super().__init__(Message, session)

    async def get_by_whatsapp_id(self, whatsapp_message_id: str) -> Message | None:
        query = select(Message).where(Message.whatsapp_message_id == whatsapp_message_id)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def get_by_sid(self, message_sid: str) -> Message | None:
        query = select(Message).where(
            (Message.twilio_message_sid == message_sid) | (Message.whatsapp_message_id == message_sid)
        )
        result = await self.session.execute(query)
        return result.scalars().first()

    async def create_message(
        self,
        conversation_id: uuid.UUID,
        direction: MessageDirection,
        sender_type: SenderType,
        message_type: MessageType = MessageType.TEXT,
        content: str | None = None,
        whatsapp_message_id: str | None = None,
        twilio_message_sid: str | None = None,
        media_metadata: dict[str, Any] | None = None,
        delivery_status: DeliveryStatus = DeliveryStatus.SENT,
        reply_to_message_id: str | None = None,
        sent_at: datetime | None = None,
        received_at: datetime | None = None,
        organization_id: uuid.UUID | None = None,
    ) -> Message:
        message = Message(
            organization_id=organization_id,
            conversation_id=conversation_id,
            direction=direction,
            sender_type=sender_type,
            message_type=message_type,
            content=content,
            whatsapp_message_id=whatsapp_message_id or twilio_message_sid,
            twilio_message_sid=twilio_message_sid,
            media_metadata=media_metadata,
            delivery_status=delivery_status,
            reply_to_message_id=reply_to_message_id,
            sent_at=sent_at,
            received_at=received_at,
        )
        self.session.add(message)
        await self.session.flush()
        return message

    async def update_delivery_status(
        self,
        message_identifier: str = "",
        status: DeliveryStatus = DeliveryStatus.SENT,
        whatsapp_message_id: str | None = None,
    ) -> Message | None:
        ident = message_identifier or whatsapp_message_id or ""
        msg = await self.get_by_sid(ident)
        if not msg:
            msg = await self.get_by_whatsapp_id(ident)

        if msg:
            # Prevent status regression (e.g., DELIVERED/READ should not regress back to SENT/QUEUED)
            terminal_statuses = {DeliveryStatus.DELIVERED, DeliveryStatus.READ}
            if msg.delivery_status in terminal_statuses and status in {
                DeliveryStatus.QUEUED,
                DeliveryStatus.ACCEPTED,
                DeliveryStatus.SENDING,
                DeliveryStatus.SENT,
                DeliveryStatus.PENDING,
            }:
                return msg

            msg.delivery_status = status
            await self.session.flush()
        return msg

    async def list_recent_messages(
        self,
        conversation_id: uuid.UUID,
        limit: int = 20,
    ) -> Sequence[Message]:
        """Fetch latest messages in chronological order for conversation context."""
        query = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        result = await self.session.execute(query)
        messages = list(result.scalars().all())
        messages.reverse()  # Return chronological order (oldest to newest)
        return messages
