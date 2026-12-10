"""Marketing campaign attribution endpoints."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.database import get_db_session
from app.dependencies.auth import require_authenticated
from app.models.campaign import CampaignAttribution
from app.models.lead import Lead
from app.models.user import User

router = APIRouter(prefix="/campaigns", tags=["Campaigns & Attribution"])


@router.get("")
async def list_campaigns(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[dict[str, Any]]:
    """List Meta advertising campaign attribution events for the organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    query = (
        select(CampaignAttribution)
        .join(Lead, Lead.id == CampaignAttribution.lead_id)
        .where(Lead.organization_id == target_org_id)
        .order_by(desc(CampaignAttribution.first_seen_at))
        .limit(limit)
        .offset(offset)
    )
    result = await session.execute(query)
    attributions = result.scalars().all()

    return [
        {
            "id": str(a.id),
            "lead_id": str(a.lead_id),
            "conversation_id": str(a.conversation_id) if a.conversation_id else None,
            "source_type": a.source_type,
            "source_id": a.source_id,
            "source_url": a.source_url,
            "source_metadata": a.source_metadata,
            "ctwa_clid": a.ctwa_clid,
            "first_seen_at": a.first_seen_at.isoformat(),
        }
        for a in attributions
    ]
