"""Repository for BusinessPlaybook and BusinessPlaybookVersion entities."""

import hashlib
import json
import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.ai_agent import AIAgent
from app.models.base import utc_now
from app.models.business_playbook import (
    BusinessPlaybook,
    BusinessPlaybookVersion,
    PlaybookVersionStatus,
)


class PlaybookRepository:
    """Data access layer for Business Playbooks and immutable versions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_org_id(self, organization_id: uuid.UUID) -> BusinessPlaybook | None:
        """Fetch playbook for organization including versions."""
        stmt = (
            select(BusinessPlaybook)
            .options(
                selectinload(BusinessPlaybook.versions),
                selectinload(BusinessPlaybook.ai_agent),
            )
            .where(BusinessPlaybook.organization_id == organization_id)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_or_create_playbook(self, organization_id: uuid.UUID) -> BusinessPlaybook:
        """Retrieve existing playbook or initialize a new playbook and agent for organization."""
        existing = await self.get_by_org_id(organization_id)
        if existing:
            return existing

        # Ensure an AIAgent exists for this org
        agent_stmt = select(AIAgent).where(AIAgent.organization_id == organization_id)
        res = await self.session.execute(agent_stmt)
        agent = res.scalar_one_or_none()
        if not agent:
            agent = AIAgent(
                organization_id=organization_id,
                name="AI Assistant",
                description="Default AI Sales Assistant",
            )
            self.session.add(agent)
            await self.session.flush()

        playbook = BusinessPlaybook(
            organization_id=organization_id,
            ai_agent_id=agent.id,
        )
        self.session.add(playbook)
        await self.session.flush()

        # Create initial draft version
        draft = BusinessPlaybookVersion(
            playbook_id=playbook.id,
            version_number=1,
            status=PlaybookVersionStatus.DRAFT,
            company_profile={
                "business_name": "My Business",
                "industry": "",
                "description": "",
                "website": "",
                "operating_hours": "Mon-Sat 10:00 AM - 7:00 PM",
                "locations": [],
                "target_customers": "",
            },
            services_and_pricing=[],
            portfolio_items=[],
            communication_config={
                "assistant_name": "AI Assistant",
                "tone": "professional, warm, and helpful",
                "language_preferences": ["en", "hi", "hinglish"],
                "response_length": "concise, 1-3 sentences",
                "greeting_style": "Friendly and direct",
                "communication_restrictions": [],
            },
            qualification_config={
                "target_fields": [],
                "max_questions_per_message": 1,
            },
            business_policies=[],
            handoff_config={
                "triggers": ["Customer requests human"],
                "handoff_message": "I will connect you with a specialist from our team right away.",
            },
            additional_knowledge="",
        )
        self.session.add(draft)
        await self.session.flush()
        return playbook

    async def get_active_version(self, playbook_id: uuid.UUID) -> BusinessPlaybookVersion | None:
        """Fetch current published active version of the playbook."""
        stmt = select(BusinessPlaybook).where(BusinessPlaybook.id == playbook_id)
        res = await self.session.execute(stmt)
        pb = res.scalar_one_or_none()
        if not pb or not pb.active_version_id:
            return None

        v_stmt = select(BusinessPlaybookVersion).where(BusinessPlaybookVersion.id == pb.active_version_id)
        v_res = await self.session.execute(v_stmt)
        return v_res.scalar_one_or_none()

    async def get_draft_version(self, playbook_id: uuid.UUID) -> BusinessPlaybookVersion | None:
        """Fetch existing un-published draft version."""
        stmt = (
            select(BusinessPlaybookVersion)
            .where(
                BusinessPlaybookVersion.playbook_id == playbook_id,
                BusinessPlaybookVersion.status == PlaybookVersionStatus.DRAFT,
            )
            .order_by(desc(BusinessPlaybookVersion.version_number))
        )
        res = await self.session.execute(stmt)
        return res.scalars().first()

    async def get_version_by_id(self, version_id: uuid.UUID) -> BusinessPlaybookVersion | None:
        """Fetch specific version by ID."""
        stmt = select(BusinessPlaybookVersion).where(BusinessPlaybookVersion.id == version_id)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def list_versions(self, playbook_id: uuid.UUID) -> Sequence[BusinessPlaybookVersion]:
        """List version history ordered from newest to oldest."""
        stmt = (
            select(BusinessPlaybookVersion)
            .where(BusinessPlaybookVersion.playbook_id == playbook_id)
            .order_by(desc(BusinessPlaybookVersion.version_number))
        )
        res = await self.session.execute(stmt)
        return res.scalars().all()

    async def save_or_update_draft(
        self,
        playbook_id: uuid.UUID,
        update_data: dict,
        user_id: uuid.UUID | None = None,
    ) -> BusinessPlaybookVersion:
        """Update existing draft or create a new draft cloned from active version."""
        draft = await self.get_draft_version(playbook_id)

        if not draft:
            # Fork new draft from active version (or start version 1)
            active = await self.get_active_version(playbook_id)
            all_versions = await self.list_versions(playbook_id)
            next_ver_num = (max([v.version_number for v in all_versions]) + 1) if all_versions else 1

            draft = BusinessPlaybookVersion(
                playbook_id=playbook_id,
                version_number=next_ver_num,
                status=PlaybookVersionStatus.DRAFT,
                company_profile=dict(active.company_profile) if active else {},
                services_and_pricing=list(active.services_and_pricing) if active else [],
                portfolio_items=list(active.portfolio_items) if active else [],
                communication_config=dict(active.communication_config) if active else {},
                qualification_config=dict(active.qualification_config) if active else {},
                business_policies=list(active.business_policies) if active else [],
                handoff_config=dict(active.handoff_config) if active else {},
                additional_knowledge=active.additional_knowledge if active else "",
                created_by=user_id,
            )
            self.session.add(draft)
            await self.session.flush()

        # Apply updates
        for field, value in update_data.items():
            if value is not None and hasattr(draft, field):
                setattr(draft, field, value)

        await self.session.flush()
        return draft

    async def publish_draft(
        self,
        playbook_id: uuid.UUID,
        compiled_prompt: str | None = None,
        content_hash: str | None = None,
    ) -> BusinessPlaybookVersion:
        """Publish the current draft and designate it as the active version."""
        draft = await self.get_draft_version(playbook_id)
        if not draft:
            raise ValueError("No active draft found to publish")

        # Archive previously active version
        active = await self.get_active_version(playbook_id)
        if active and active.id != draft.id:
            active.status = PlaybookVersionStatus.ARCHIVED

        draft.status = PlaybookVersionStatus.PUBLISHED
        draft.published_at = utc_now()
        draft.compiled_prompt = compiled_prompt
        draft.content_hash = content_hash or hashlib.sha256(
            json.dumps(draft.company_profile, sort_keys=True).encode("utf-8")
        ).hexdigest()

        # Update playbook active pointer
        pb_stmt = select(BusinessPlaybook).where(BusinessPlaybook.id == playbook_id)
        res = await self.session.execute(pb_stmt)
        pb = res.scalar_one()
        pb.active_version_id = draft.id

        await self.session.flush()
        return draft

    async def rollback_to_version(
        self,
        playbook_id: uuid.UUID,
        target_version_id: uuid.UUID,
    ) -> BusinessPlaybookVersion:
        """Switch active version to a previously published/archived version."""
        target = await self.get_version_by_id(target_version_id)
        if not target or target.playbook_id != playbook_id:
            raise ValueError("Target version does not exist in this playbook")

        active = await self.get_active_version(playbook_id)
        if active and active.id != target.id:
            active.status = PlaybookVersionStatus.ARCHIVED

        target.status = PlaybookVersionStatus.PUBLISHED
        target.published_at = utc_now()

        pb_stmt = select(BusinessPlaybook).where(BusinessPlaybook.id == playbook_id)
        res = await self.session.execute(pb_stmt)
        pb = res.scalar_one()
        pb.active_version_id = target.id

        await self.session.flush()
        return target
