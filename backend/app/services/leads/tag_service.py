"""Tagging engine enforcing allowlists, preventing duplicates, and applying rule-based tags."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tag import LeadTag, TagAssignmentSource
from app.repositories.tag_repository import TagRepository
from app.schemas.ai import AIAnalysisResult


class LeadTagService:
    """Manages lead tag assignments with allowlists and deduplication."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.tag_repo = TagRepository(session)

    async def apply_ai_suggested_tags(
        self,
        lead_id: uuid.UUID,
        analysis: AIAnalysisResult,
    ) -> list[LeadTag]:
        """Apply AI-recommended tags, strictly validating against the active catalog allowlist."""
        if not analysis.suggested_tags:
            return []

        active_tags = await self.tag_repo.list_active_tags()
        # Case-insensitive allowlist lookup
        active_tags_by_name = {t.name.strip().lower(): t for t in active_tags}

        applied: list[LeadTag] = []
        for tag_name in analysis.suggested_tags:
            normalized = tag_name.strip().lower()
            matching_tag = active_tags_by_name.get(normalized)
            if matching_tag:
                lead_tag, is_new = await self.tag_repo.assign_tag(
                    lead_id=lead_id,
                    tag_id=matching_tag.id,
                    assignment_source=TagAssignmentSource.AI,
                )
                if is_new:
                    applied.append(lead_tag)

        # Apply rule-based action tags if conditions are met
        if analysis.callback_requested:
            cb_tag = active_tags_by_name.get("callback requested")
            if cb_tag:
                lead_tag, is_new = await self.tag_repo.assign_tag(
                    lead_id=lead_id,
                    tag_id=cb_tag.id,
                    assignment_source=TagAssignmentSource.RULE,
                )
                if is_new:
                    applied.append(lead_tag)

        if analysis.human_handoff_requested:
            handoff_tag = active_tags_by_name.get("human assistance")
            if handoff_tag:
                lead_tag, is_new = await self.tag_repo.assign_tag(
                    lead_id=lead_id,
                    tag_id=handoff_tag.id,
                    assignment_source=TagAssignmentSource.RULE,
                )
                if is_new:
                    applied.append(lead_tag)

        return applied
