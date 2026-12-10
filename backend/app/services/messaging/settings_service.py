"""Per-workspace messaging settings (created with defaults on first read)."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.messaging import MessagingSettings


async def get_messaging_settings(session: AsyncSession, organization_id: uuid.UUID) -> MessagingSettings:
    result = await session.execute(
        select(MessagingSettings).where(MessagingSettings.organization_id == organization_id)
    )
    record = result.scalars().first()
    if record is None:
        record = MessagingSettings(organization_id=organization_id)
        session.add(record)
        await session.flush()
    return record
