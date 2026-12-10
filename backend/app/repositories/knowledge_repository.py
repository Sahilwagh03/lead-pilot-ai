"""Knowledge base repository for business grounding and FAQ entries."""

import uuid
from collections.abc import Sequence

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KnowledgeCategory, KnowledgeEntry
from app.repositories.base import BaseRepository


class KnowledgeRepository(BaseRepository[KnowledgeEntry]):
    def __init__(self, session: AsyncSession):
        super().__init__(KnowledgeEntry, session)

    async def get_active_entries(
        self,
        organization_id: uuid.UUID | None,
        category: KnowledgeCategory | None = None,
        language: str | None = None,
    ) -> Sequence[KnowledgeEntry]:
        """Fetch active knowledge entries for AI grounding."""
        query = select(KnowledgeEntry).where(
            KnowledgeEntry.organization_id == organization_id,
            KnowledgeEntry.is_active.is_(True),
        )
        if category:
            query = query.where(KnowledgeEntry.category == category)
        if language:
            query = query.where(KnowledgeEntry.language == language)
        query = query.order_by(KnowledgeEntry.category, KnowledgeEntry.title)
        result = await self.session.execute(query)
        return result.scalars().all()

    async def get_for_org(
        self, entry_id: uuid.UUID, organization_id: uuid.UUID
    ) -> KnowledgeEntry | None:
        result = await self.session.execute(
            select(KnowledgeEntry).where(
                KnowledgeEntry.id == entry_id,
                KnowledgeEntry.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_filtered(
        self,
        organization_id: uuid.UUID,
        category: str | None = None,
        language: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[Sequence[KnowledgeEntry], int]:
        query = select(KnowledgeEntry).where(KnowledgeEntry.organization_id == organization_id)
        if category:
            query = query.where(KnowledgeEntry.category == category)
        if language:
            query = query.where(KnowledgeEntry.language == language)
        if search:
            pattern = f"%{search.strip()}%"
            query = query.where(
                (KnowledgeEntry.title.ilike(pattern))
                | (KnowledgeEntry.content.ilike(pattern))
                | (KnowledgeEntry.question.ilike(pattern))
            )

        count_query = select(func.count()).select_from(query.subquery())
        total = (await self.session.execute(count_query)).scalar() or 0

        query = query.order_by(desc(KnowledgeEntry.created_at)).limit(limit).offset(offset)
        result = await self.session.execute(query)
        return result.scalars().all(), total
