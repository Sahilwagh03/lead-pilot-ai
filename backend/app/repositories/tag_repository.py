"""Tag repository managing catalog tags and lead tag associations."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.tag import LeadTag, Tag, TagAssignmentSource
from app.repositories.base import BaseRepository


class TagRepository(BaseRepository[Tag]):
    def __init__(self, session: AsyncSession):
        super().__init__(Tag, session)

    async def get_by_name(self, name: str) -> Tag | None:
        query = select(Tag).where(Tag.name.ilike(name.strip()))
        result = await self.session.execute(query)
        return result.scalars().first()

    async def list_active_tags(self) -> Sequence[Tag]:
        query = select(Tag).where(Tag.is_active.is_(True)).order_by(Tag.category, Tag.name)
        result = await self.session.execute(query)
        return result.scalars().all()

    async def get_lead_tags(self, lead_id: uuid.UUID) -> Sequence[LeadTag]:
        query = (
            select(LeadTag)
            .where(LeadTag.lead_id == lead_id)
            .options(selectinload(LeadTag.tag))
        )
        result = await self.session.execute(query)
        return result.scalars().all()

    async def assign_tag(
        self,
        lead_id: uuid.UUID,
        tag_id: uuid.UUID,
        assignment_source: TagAssignmentSource = TagAssignmentSource.AI,
        assigned_by: uuid.UUID | None = None,
    ) -> tuple[LeadTag, bool]:
        """Assign tag to a lead idempotently, avoiding duplicates."""
        query = select(LeadTag).where(
            LeadTag.lead_id == lead_id,
            LeadTag.tag_id == tag_id,
        )
        existing = (await self.session.execute(query)).scalars().first()
        if existing:
            return existing, False

        lead_tag = LeadTag(
            lead_id=lead_id,
            tag_id=tag_id,
            assignment_source=assignment_source,
            assigned_by=assigned_by,
        )
        self.session.add(lead_tag)
        await self.session.flush()
        return lead_tag, True

    async def remove_tag(self, lead_id: uuid.UUID, tag_id: uuid.UUID) -> bool:
        query = select(LeadTag).where(
            LeadTag.lead_id == lead_id,
            LeadTag.tag_id == tag_id,
        )
        existing = (await self.session.execute(query)).scalars().first()
        if existing:
            await self.session.delete(existing)
            await self.session.flush()
            return True
        return False
