"""Shared preview service: runs the AI against draft or a candidate version snapshot."""

import copy
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ai.client import GeminiAIClient
from app.services.ai.context_builder import RuntimeContext
from app.repositories.playbook_repository import PlaybookRepository


async def run_preview(
    session: AsyncSession,
    organization_id: uuid.UUID,
    message: str,
    history: list[dict[str, str]],
    version_snapshot: dict | None = None,
    use_draft: bool = False,
) -> str:
    """Run a single AI preview turn. If version_snapshot is given, build a temporary version object."""
    from app.models.business_playbook import BusinessPlaybookVersion, PlaybookVersionStatus
    from app.services.playbook.compiler import PromptCompilerService
    from app.models.base import utc_now

    repo = PlaybookRepository(session)

    if version_snapshot:
        # Build a transient version object (not persisted)
        version = BusinessPlaybookVersion(
            id=uuid.uuid4(),
            playbook_id=uuid.uuid4(),
            version_number=0,
            status=PlaybookVersionStatus.PUBLISHED,
            company_profile=version_snapshot.get("company_profile", {}),
            services_and_pricing=version_snapshot.get("services_and_pricing", []),
            portfolio_items=version_snapshot.get("portfolio_items", []),
            communication_config=version_snapshot.get("communication_config", {}),
            qualification_config=version_snapshot.get("qualification_config", {}),
            business_policies=version_snapshot.get("business_policies", []),
            handoff_config=version_snapshot.get("handoff_config", {}),
            additional_knowledge=version_snapshot.get("additional_knowledge", ""),
            created_at=utc_now(),
            content_hash="preview-" + str(uuid.uuid4())[:8],
        )
    else:
        pb = await repo.get_or_create_playbook(organization_id)
        version = None
        if use_draft:
            version = await repo.get_draft_version(pb.id)
        if not version:
            version = await repo.get_active_version(pb.id)
        if not version:
            return "No playbook configured yet."

    ctx = RuntimeContext(
        organization_id=organization_id,
        conversation_id=uuid.uuid4(),
        lead_id=uuid.uuid4(),
        lead_name="Preview Customer",
        phone="+919999999999",
        existing_tags=[],
        qualification={},
        conversation_summary=None,
        confirmed_facts=[],
        history=[{"role": m.get("role", "user"), "content": m.get("content", "")} for m in history],
        latest_customer_message=message,
    )

    client = await GeminiAIClient.for_organization(organization_id, session)
    analysis, _ = await client.generate_with_playbook(
        runtime_context=ctx,
        playbook_version=version,
        allowed_tags=[],
    )
    return analysis.reply
