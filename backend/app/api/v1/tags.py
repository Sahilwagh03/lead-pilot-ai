"""Tag management endpoints."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import ConflictException, NotFoundException
from app.dependencies.auth import require_authenticated, require_manager
from app.models.tag import Tag
from app.models.user import User
from app.repositories.tag_repository import TagRepository
from app.schemas.tag import TagCreate, TagResponse, TagUpdate

router = APIRouter(prefix="/tags", tags=["Tags"])


@router.get("", response_model=list[TagResponse])
async def list_tags(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[TagResponse]:
    """List all available tags."""
    tag_repo = TagRepository(session)
    tags = await tag_repo.list_active_tags()
    return [TagResponse.model_validate(t) for t in tags]


@router.post("", response_model=TagResponse, status_code=status.HTTP_201_CREATED)
async def create_tag(
    payload: TagCreate,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_manager),
) -> TagResponse:
    """Create a new tag (Manager/Admin only)."""
    tag_repo = TagRepository(session)
    existing = await tag_repo.get_by_name(payload.name)
    if existing:
        raise ConflictException(f"Tag with name '{payload.name}' already exists")

    tag = Tag(
        name=payload.name.strip(),
        category=payload.category,
        description=payload.description,
        color=payload.color,
        is_active=payload.is_active,
    )
    await tag_repo.create(tag)
    await session.commit()
    await session.refresh(tag)
    return TagResponse.model_validate(tag)


@router.patch("/{id}", response_model=TagResponse)
async def update_tag(
    id: uuid.UUID,
    payload: TagUpdate,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_manager),
) -> TagResponse:
    """Update tag properties."""
    tag_repo = TagRepository(session)
    tag = await tag_repo.get_by_id(id)
    if not tag:
        raise NotFoundException("Tag not found")

    if payload.name is not None:
        tag.name = payload.name.strip()
    if payload.category is not None:
        tag.category = payload.category
    if payload.description is not None:
        tag.description = payload.description
    if payload.color is not None:
        tag.color = payload.color
    if payload.is_active is not None:
        tag.is_active = payload.is_active

    await session.commit()
    await session.refresh(tag)
    return TagResponse.model_validate(tag)


@router.delete("/{id}", status_code=status.HTTP_200_OK)
async def delete_tag(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_manager),
):
    """Delete a tag."""
    tag_repo = TagRepository(session)
    tag = await tag_repo.get_by_id(id)
    if not tag:
        raise NotFoundException("Tag not found")

    await tag_repo.delete(tag)
    await session.commit()
    return {"success": True, "message": "Tag deleted"}
