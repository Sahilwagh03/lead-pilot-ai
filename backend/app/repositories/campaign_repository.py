"""Campaign attribution repository for Meta Click-to-WhatsApp referral storage."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.campaign import CampaignAttribution
from app.repositories.base import BaseRepository


class CampaignRepository(BaseRepository[CampaignAttribution]):
    def __init__(self, session: AsyncSession):
        super().__init__(CampaignAttribution, session)

    async def create_attribution(
        self,
        lead_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
        referral_data: dict[str, Any],
    ) -> CampaignAttribution:
        attribution = CampaignAttribution(
            lead_id=lead_id,
            conversation_id=conversation_id,
            source_type=referral_data.get("source_type", "ad"),
            source_id=referral_data.get("source_id"),
            source_url=referral_data.get("source_url"),
            source_metadata={
                "headline": referral_data.get("headline"),
                "body": referral_data.get("body"),
                "media_type": referral_data.get("media_type"),
            },
            ctwa_clid=referral_data.get("ctwa_clid"),
        )
        self.session.add(attribution)
        await self.session.flush()
        return attribution
