"""Knowledge Base management endpoints for AI grounding."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import NotFoundException
from app.dependencies.auth import require_authenticated
from app.models.knowledge import KnowledgeEntry
from app.models.organization import OrganizationRole
from app.models.user import User
from app.repositories.knowledge_repository import KnowledgeRepository
from app.schemas.knowledge import KnowledgeCreate, KnowledgeResponse, KnowledgeUpdate
from app.api.v1.playbook import _resolve_authorized_org_id

_WRITE_ROLES = [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base"])


@router.get("", response_model=list[KnowledgeResponse])
async def list_knowledge(
    category: str | None = Query(None, description="Filter by category"),
    language: str | None = Query(None, description="Filter by language code"),
    search: str | None = Query(None, description="Search question or content"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[KnowledgeResponse]:
    """List knowledge base entries for the organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    know_repo = KnowledgeRepository(session)
    entries, _ = await know_repo.list_filtered(
        organization_id=target_org_id,
        category=category,
        language=language,
        search=search,
        limit=limit,
        offset=offset,
    )
    return [KnowledgeResponse.model_validate(e) for e in entries]


@router.post("", response_model=KnowledgeResponse, status_code=status.HTTP_201_CREATED)
async def create_knowledge_entry(
    payload: KnowledgeCreate,
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> KnowledgeResponse:
    """Create a new knowledge base entry in the organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session, _WRITE_ROLES)
    know_repo = KnowledgeRepository(session)
    entry = KnowledgeEntry(
        organization_id=target_org_id,
        category=payload.category,
        title=payload.title.strip(),
        question=payload.question,
        answer=payload.answer,
        content=payload.content,
        language=payload.language,
        is_active=payload.is_active,
    )
    await know_repo.create(entry)
    await session.commit()
    await session.refresh(entry)
    return KnowledgeResponse.model_validate(entry)


@router.patch("/{id}", response_model=KnowledgeResponse)
async def update_knowledge_entry(
    id: uuid.UUID,
    payload: KnowledgeUpdate,
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> KnowledgeResponse:
    """Update a knowledge base entry in the organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session, _WRITE_ROLES)
    know_repo = KnowledgeRepository(session)
    entry = await know_repo.get_for_org(id, target_org_id)
    if not entry:
        raise NotFoundException("Knowledge entry not found")

    if payload.category is not None:
        entry.category = payload.category
    if payload.title is not None:
        entry.title = payload.title.strip()
    if payload.question is not None:
        entry.question = payload.question
    if payload.answer is not None:
        entry.answer = payload.answer
    if payload.content is not None:
        entry.content = payload.content
    if payload.language is not None:
        entry.language = payload.language
    if payload.is_active is not None:
        entry.is_active = payload.is_active

    await session.commit()
    await session.refresh(entry)
    return KnowledgeResponse.model_validate(entry)


@router.delete("/{id}", status_code=status.HTTP_200_OK)
async def delete_knowledge_entry(
    id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
):
    """Delete a knowledge entry from the organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session, _WRITE_ROLES)
    know_repo = KnowledgeRepository(session)
    entry = await know_repo.get_for_org(id, target_org_id)
    if not entry:
        raise NotFoundException("Knowledge entry not found")

    await know_repo.delete(entry)
    await session.commit()
    return {"success": True, "message": "Knowledge entry deleted"}
