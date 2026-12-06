"""Webhook repository for idempotency checks and audit logging."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import utc_now
from app.models.webhook_event import WebhookEvent, WebhookProcessingStatus
from app.repositories.base import BaseRepository


class WebhookRepository(BaseRepository[WebhookEvent]):
    def __init__(self, session: AsyncSession):
        super().__init__(WebhookEvent, session)

    async def get_by_event_id(self, event_id: str) -> WebhookEvent | None:
        query = select(WebhookEvent).where(WebhookEvent.event_id == event_id)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def record_event(
        self,
        event_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> tuple[WebhookEvent, bool]:
        """Record incoming webhook event idempotently.

        Returns:
            (WebhookEvent, is_new): True if newly inserted, False if already received.
        """
        existing = await self.get_by_event_id(event_id)
        if existing:
            return existing, False

        event = WebhookEvent(
            event_id=event_id,
            event_type=event_type,
            processing_status=WebhookProcessingStatus.RECEIVED,
            payload=payload,
        )
        self.session.add(event)
        await self.session.flush()
        return event, True

    async def mark_processed(
        self,
        event_id: str,
        status: WebhookProcessingStatus = WebhookProcessingStatus.COMPLETED,
    ) -> None:
        event = await self.get_by_event_id(event_id)
        if event:
            event.processing_status = status
            event.processed_at = utc_now()
            await self.session.flush()
