"""Business Playbook REST API endpoints for draft editing, validation, publishing, and rollback."""

import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.dependencies.auth import get_current_user, require_authenticated
from app.models.organization import OrganizationRole
from app.models.user import User, UserRole
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.playbook import (
    PlaybookDraftUpdate,
    PlaybookResponse,
    PlaybookVersionResponse,
    ValidationResultResponse,
)
from app.services.playbook.service import PlaybookService

router = APIRouter(prefix="/playbook", tags=["Business Playbook"])

DEFAULT_ORG_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


async def _resolve_authorized_org_id(
    org_id: uuid.UUID | None,
    current_user: User,
    session: AsyncSession,
    required_roles: list[OrganizationRole] | None = None,
) -> uuid.UUID:
    """Resolve and verify user authorization for target organization."""
    org_repo = OrganizationRepository(session)

    if not org_id:
        user_orgs = await org_repo.list_for_user(current_user.id)
        if user_orgs:
            org_id = user_orgs[0].id
        elif current_user.role == UserRole.ADMIN:
            org_id = DEFAULT_ORG_ID
        else:
            raise NotFoundException("No organization found for current user")

    # Global system admin has access
    if current_user.role == UserRole.ADMIN:
        return org_id

    role = await org_repo.get_user_role(organization_id=org_id, user_id=current_user.id)
    if not role:
        raise ForbiddenException("You are not a member of this organization")

    if required_roles and role not in required_roles:
        raise ForbiddenException(f"Organization role '{role.value}' is not authorized. Required: {[r.value for r in required_roles]}")

    return org_id


@router.get("", response_model=PlaybookResponse)
async def get_playbook(
    organization_id: uuid.UUID | None = Query(None, description="Organization ID (defaults to user primary org)"),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> PlaybookResponse:
    """Fetch the playbook configuration with active and draft versions."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    service = PlaybookService(session)
    pb = await service.get_or_initialize_playbook(target_org_id)
    await session.commit()

    active_v = await service.repo.get_active_version(pb.id)
    draft_v = await service.repo.get_draft_version(pb.id)

    return PlaybookResponse(
        id=pb.id,
        organization_id=pb.organization_id,
        ai_agent_id=pb.ai_agent_id,
        active_version_id=pb.active_version_id,
        active_version=PlaybookVersionResponse.model_validate(active_v) if active_v else None,
        draft_version=PlaybookVersionResponse.model_validate(draft_v) if draft_v else None,
    )


@router.put("/draft", response_model=PlaybookVersionResponse)
async def update_draft(
    payload: PlaybookDraftUpdate,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> PlaybookVersionResponse:
    """Update draft sections without affecting live AI behavior."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]
    )
    service = PlaybookService(session)
    draft = await service.save_draft(target_org_id, payload, user_id=current_user.id)
    return PlaybookVersionResponse.model_validate(draft)


@router.post("/validate", response_model=ValidationResultResponse)
async def validate_draft(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> ValidationResultResponse:
    """Validate completeness and safety of the current draft before publishing."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    service = PlaybookService(session)
    pb = await service.get_or_initialize_playbook(target_org_id)
    draft = await service.repo.get_draft_version(pb.id)
    if not draft:
        active = await service.repo.get_active_version(pb.id)
        if active:
            return service.validate_version_data(active)
        return ValidationResultResponse(is_valid=False, errors=["No draft or active playbook found."], warnings=[])

    return service.validate_version_data(draft)


@router.post("/publish", response_model=PlaybookVersionResponse, status_code=status.HTTP_200_OK)
async def publish_playbook(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> PlaybookVersionResponse:
    """Publish current draft into an active, immutable version that drives live AI replies."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN]
    )
    service = PlaybookService(session)
    published = await service.publish_playbook(target_org_id, user_id=current_user.id)
    return PlaybookVersionResponse.model_validate(published)


@router.get("/versions", response_model=list[PlaybookVersionResponse])
async def list_playbook_versions(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> list[PlaybookVersionResponse]:
    """List historical immutable versions of the playbook."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    service = PlaybookService(session)
    pb = await service.get_or_initialize_playbook(target_org_id)
    versions = await service.repo.list_versions(pb.id)
    return [PlaybookVersionResponse.model_validate(v) for v in versions]


@router.post("/rollback/{version_id}", response_model=PlaybookVersionResponse)
async def rollback_playbook(
    version_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> PlaybookVersionResponse:
    """Roll back active configuration to a previously published version."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN]
    )
    service = PlaybookService(session)
    rolled_back = await service.rollback(target_org_id, version_id)
    return PlaybookVersionResponse.model_validate(rolled_back)
