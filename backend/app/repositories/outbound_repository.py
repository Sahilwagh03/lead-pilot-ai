"""Outbound message repository for tracking provider dispatches."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import SenderType
from app.models.outbound_message import OutboundMessage
from app.repositories.base import BaseRepository


class OutboundRepository(BaseRepository[OutboundMessage]):
    def __init__(self, session: AsyncSession):
        super().__init__(OutboundMessage, session)

    async def get_by_sid(self, twilio_message_sid: str) -> OutboundMessage | None:
        query = select(OutboundMessage).where(OutboundMessage.twilio_message_sid == twilio_message_sid)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def create_outbound(
        self,
        conversation_id: uuid.UUID,
        recipient: str,
        content: str | None = None,
        template_sid: str | None = None,
        twilio_message_sid: str | None = None,
        sender_type: SenderType = SenderType.AI,
        status: str = "QUEUED",
        provider_error_code: str | None = None,
        provider_error_message: str | None = None,
    ) -> OutboundMessage:
        outbound = OutboundMessage(
            conversation_id=conversation_id,
            recipient=recipient,
            content=content,
            template_sid=template_sid,
            twilio_message_sid=twilio_message_sid,
            sender_type=sender_type,
            status=status,
            provider_error_code=provider_error_code,
            provider_error_message=provider_error_message,
        )
        self.session.add(outbound)
        await self.session.flush()
        return outbound

    async def update_status(
        self,
        twilio_message_sid: str,
        status: str,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> OutboundMessage | None:
        outbound = await self.get_by_sid(twilio_message_sid)
        if outbound:
            outbound.status = status
            if error_code:
                outbound.provider_error_code = error_code
            if error_message:
                outbound.provider_error_message = error_message
            await self.session.flush()
        return outbound
