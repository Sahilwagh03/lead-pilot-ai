"""Repository for automation and business settings."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import utc_now
from app.models.settings import AutomationSetting
from app.repositories.base import BaseRepository


class SettingsRepository(BaseRepository[AutomationSetting]):
    def __init__(self, session: AsyncSession):
        super().__init__(AutomationSetting, session)

    async def get_or_create_settings(self) -> AutomationSetting:
        result = await self.session.execute(select(AutomationSetting).limit(1))
        settings_record = result.scalars().first()

        if not settings_record:
            settings_record = AutomationSetting()
            self.session.add(settings_record)
            await self.session.flush()

        return settings_record

    async def update_settings(self, updates: dict[str, Any]) -> AutomationSetting:
        record = await self.get_or_create_settings()
        for key, value in updates.items():
            if value is not None and hasattr(record, key):
                setattr(record, key, value)
        record.updated_at = utc_now()
        await self.session.flush()
        return record
