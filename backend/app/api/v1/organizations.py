"""Organization and WhatsApp channel management endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, ConflictException, ForbiddenException, NotFoundException
from app.core.security import generate_initial_password, hash_password
from app.dependencies.auth import (
    OrgAccessChecker,
    get_current_user,
    require_authenticated,
    require_org_admin,
    require_org_member,
    require_org_owner,
)
from app.models.organization import Organization, OrganizationRole, OrganizationUser
from app.models.user import User, UserRole
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationMemberCreate,
    OrganizationMemberResponse,
    OrganizationMemberUpdate,
    OrganizationResponse,
    OrganizationUpdate,
    WhatsAppChannelCreate,
    WhatsAppChannelResponse,
)
from app.schemas.playbook import CompanyProfileSchema, PlaybookDraftUpdate
from app.services.playbook.service import PlaybookService
from app.services.rbac.service import RBACService

router = APIRouter(prefix="/organizations", tags=["Organizations"])
DEFAULT_ORG_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("", response_model=list[OrganizationResponse])
async def list_organizations(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> list[OrganizationResponse]:
    """List organizations the user belongs to (or all if system ADMIN)."""
    repo = OrganizationRepository(session)
    if current_user.role == UserRole.ADMIN:
        orgs = await repo.list_all(limit=limit, offset=offset)
    else:
        orgs = await repo.list_for_user(current_user.id)
    return [OrganizationResponse.model_validate(o) for o in orgs]


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate,
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationResponse:
    """Create a new organization and optionally provision its initial OWNER with a temporary password."""
    repo = OrganizationRepository(session)
    user_repo = UserRepository(session)
    existing = await repo.get_by_slug(payload.slug)
    if existing:
        raise ConflictException(f"Organization slug '{payload.slug}' is already taken")

    org = await repo.create_organization(
        name=payload.name,
        slug=payload.slug,
        industry=payload.industry,
        description=payload.description,
        website=payload.website,
        timezone=payload.timezone,
        default_language=payload.default_language,
    )

    rbac_service = RBACService(session)
    default_roles = await rbac_service.seed_default_roles_for_org(org.id)
    owner_role = default_roles.get("owner")

    pb_service = PlaybookService(session)
    pb = await pb_service.get_or_initialize_playbook(org.id)
    await pb_service.repo.save_or_update_draft(
        playbook_id=pb.id,
        update_data=PlaybookDraftUpdate(
            company_profile=CompanyProfileSchema(
                business_name=payload.name.strip(),
                industry=payload.industry,
            )
        ).model_dump(exclude_unset=True),
        user_id=current_user.id,
    )

    owner_temp_password: str | None = None
    if payload.owner_email:
        owner_user = await user_repo.get_by_email(payload.owner_email)
        if not owner_user:
            owner_temp_password = payload.owner_password or generate_initial_password()
            owner_user = User(
                name=(payload.owner_name or f"{payload.name} Owner").strip(),
                email=payload.owner_email.lower().strip(),
                password_hash=hash_password(owner_temp_password),
                role=UserRole.MANAGER,
                is_active=True,
                must_change_password=True,
            )
            await user_repo.create(owner_user)
        target_owner_id = owner_user.id
    else:
        target_owner_id = current_user.id

    await repo.add_user_to_org(
        organization_id=org.id,
        user_id=target_owner_id,
        role=OrganizationRole.OWNER,
        custom_role_id=owner_role.id if owner_role else None,
    )

    await session.commit()
    await session.refresh(org)
    resp = OrganizationResponse.model_validate(org)
    resp.owner_temporary_password = owner_temp_password
    return resp


@router.get("/{id}", response_model=OrganizationResponse)
async def get_organization(
    org: Organization = Depends(require_org_member),
) -> OrganizationResponse:
    """Fetch organization details by ID (requires membership or system ADMIN)."""
    return OrganizationResponse.model_validate(org)


@router.patch("/{id}", response_model=OrganizationResponse)
async def update_organization(
    payload: OrganizationUpdate,
    org: Organization = Depends(require_org_admin),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationResponse:
    """Update organization details and keep centralized Playbook company_profile in sync."""
    update_data = payload.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        setattr(org, field, val)

    # Sync shared identity fields (name, industry, website) to Playbook company_profile
    if any(k in update_data for k in ("name", "industry", "website")):
        pb_service = PlaybookService(session)
        pb = await pb_service.get_or_initialize_playbook(org.id)
        existing_v = await pb_service.repo.get_draft_version(pb.id) or await pb_service.repo.get_active_version(pb.id)
        cp = dict(existing_v.company_profile or {}) if existing_v else {}
        if org.name:
            cp["business_name"] = org.name
        if org.industry is not None:
            cp["industry"] = org.industry
        if org.website is not None:
            cp["website"] = org.website
        await pb_service.repo.save_or_update_draft(
            playbook_id=pb.id,
            update_data={"company_profile": cp},
            user_id=current_user.id,
        )

    await session.commit()
    await session.refresh(org)
    return OrganizationResponse.model_validate(org)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_organization(
    org: Organization = Depends(require_org_owner),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete an organization and all associated data (leads, conversations, playbooks, roles, and org-only users)."""
    if org.id == DEFAULT_ORG_ID:
        raise BadRequestException("Cannot delete the default system organization")

    member_rows = (
        await session.execute(
            select(OrganizationUser.user_id).where(OrganizationUser.organization_id == org.id)
        )
    ).scalars().all()

    orphan_user_ids: list[uuid.UUID] = []
    for uid in set(member_rows):
        other_membership = (
            await session.execute(
                select(OrganizationUser.id).where(
                    OrganizationUser.user_id == uid,
                    OrganizationUser.organization_id != org.id,
                )
            )
        ).first()
        if not other_membership:
            user_obj = (await session.execute(select(User).where(User.id == uid))).scalar_one_or_none()
            if user_obj and user_obj.role != UserRole.ADMIN:
                orphan_user_ids.append(uid)

    await session.delete(org)
    await session.flush()

    if orphan_user_ids:
        await session.execute(delete(User).where(User.id.in_(orphan_user_ids)))

    await session.commit()


@router.get("/{id}/channels", response_model=list[WhatsAppChannelResponse])
async def list_channels(
    org: Organization = Depends(require_org_member),
    session: AsyncSession = Depends(get_db_session),
) -> list[WhatsAppChannelResponse]:
    """List WhatsApp channels configured for an organization."""
    repo = OrganizationRepository(session)
    channels = await repo.list_channels(org.id)
    return [WhatsAppChannelResponse.model_validate(c) for c in channels]


@router.post("/{id}/channels", response_model=WhatsAppChannelResponse, status_code=status.HTTP_201_CREATED)
async def register_channel(
    payload: WhatsAppChannelCreate,
    org: Organization = Depends(require_org_admin),
    session: AsyncSession = Depends(get_db_session),
) -> WhatsAppChannelResponse:
    """Register a new WhatsApp channel binding for an organization."""
    repo = OrganizationRepository(session)
    existing = await repo.get_channel_by_phone_number_id(payload.phone_number_id)
    if existing:
        raise ConflictException(f"Phone number ID '{payload.phone_number_id}' is already registered to another channel")

    channel = await repo.create_channel(
        organization_id=org.id,
        phone_number_id=payload.phone_number_id,
        provider=payload.provider,
        waba_id=payload.waba_id,
        display_phone_number=payload.display_phone_number,
    )
    await session.commit()
    await session.refresh(channel)
    return WhatsAppChannelResponse.model_validate(channel)


def _to_member_response(org_user, temporary_password: str | None = None) -> OrganizationMemberResponse:
    return OrganizationMemberResponse(
        id=org_user.id,
        organization_id=org_user.organization_id,
        user_id=org_user.user_id,
        name=org_user.user.name,
        email=org_user.user.email,
        role=org_user.role,
        custom_role_id=org_user.custom_role_id,
        custom_role_name=org_user.custom_role.name if org_user.custom_role else org_user.role.value.capitalize(),
        is_active=org_user.user.is_active,
        must_change_password=org_user.user.must_change_password,
        temporary_password=temporary_password,
        created_at=org_user.created_at,
    )


require_org_manager = OrgAccessChecker([OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER])


@router.get("/{id}/members", response_model=list[OrganizationMemberResponse])
async def list_organization_members(
    org: Organization = Depends(require_org_member),
    session: AsyncSession = Depends(get_db_session),
) -> list[OrganizationMemberResponse]:
    """List all team members belonging to this organization."""
    repo = OrganizationRepository(session)
    members = await repo.list_members(org.id)
    return [_to_member_response(m) for m in members if m.user]


@router.post("/{id}/members", response_model=OrganizationMemberResponse, status_code=status.HTTP_201_CREATED)
async def add_organization_member(
    payload: OrganizationMemberCreate,
    org: Organization = Depends(require_org_manager),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationMemberResponse:
    """Create or link a user to this organization with an RBAC role and initial password."""
    org_repo = OrganizationRepository(session)
    user_repo = UserRepository(session)
    rbac_service = RBACService(session)
    default_roles = await rbac_service.seed_default_roles_for_org(org.id)

    if payload.role == OrganizationRole.OWNER and current_user.role != UserRole.ADMIN:
        actor_role = await org_repo.get_user_role(org.id, current_user.id)
        if actor_role != OrganizationRole.OWNER:
            raise ForbiddenException("Only an organization OWNER or SuperAdmin can assign the OWNER role")

    if current_user.role != UserRole.ADMIN:
        actor_role = await org_repo.get_user_role(org.id, current_user.id)
        if actor_role == OrganizationRole.MANAGER and payload.role in (OrganizationRole.OWNER, OrganizationRole.ADMIN):
            raise ForbiddenException("Managers can only assign MANAGER or AGENT roles")

    resolved_custom_role_id = payload.custom_role_id
    if resolved_custom_role_id:
        custom_role = await rbac_service.get_role_with_permissions(resolved_custom_role_id)
        if not custom_role or custom_role.organization_id != org.id:
            raise BadRequestException("Invalid custom_role_id for this organization")
    else:
        matched_role = default_roles.get(payload.role.value.lower())
        resolved_custom_role_id = matched_role.id if matched_role else None

    temp_password_plain: str | None = None
    user = await user_repo.get_by_email(payload.email)
    if user:
        existing_membership = await org_repo.get_member(org.id, user.id)
        if existing_membership:
            raise ConflictException(f"User '{payload.email}' is already a member of this organization")
    else:
        temp_password_plain = payload.password or generate_initial_password()
        global_role = (
            UserRole.MANAGER
            if payload.role in (OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER)
            else UserRole.AGENT
        )
        user = User(
            name=payload.name.strip(),
            email=payload.email.lower().strip(),
            password_hash=hash_password(temp_password_plain),
            role=global_role,
            is_active=True,
            must_change_password=True,
        )
        await user_repo.create(user)

    membership = await org_repo.add_user_to_org(
        organization_id=org.id,
        user_id=user.id,
        role=payload.role,
        custom_role_id=resolved_custom_role_id,
    )
    await session.commit()
    loaded = await org_repo.get_member(org.id, user.id)
    return _to_member_response(loaded or membership, temporary_password=temp_password_plain)


@router.patch("/{id}/members/{user_id}", response_model=OrganizationMemberResponse)
async def update_organization_member(
    user_id: uuid.UUID,
    payload: OrganizationMemberUpdate,
    org: Organization = Depends(require_org_admin),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationMemberResponse:
    """Update a member's organization role, custom RBAC role, or active status."""
    org_repo = OrganizationRepository(session)
    rbac_service = RBACService(session)
    membership = await org_repo.get_member(org.id, user_id)
    if not membership or not membership.user:
        raise NotFoundException("Organization member not found")

    if payload.role is not None:
        if payload.role == OrganizationRole.OWNER and current_user.role != UserRole.ADMIN:
            actor_role = await org_repo.get_user_role(org.id, current_user.id)
            if actor_role != OrganizationRole.OWNER:
                raise ForbiddenException("Only an organization OWNER or SuperAdmin can assign the OWNER role")

        if membership.role == OrganizationRole.OWNER and payload.role != OrganizationRole.OWNER:
            all_members = await org_repo.list_members(org.id)
            owner_count = sum(1 for m in all_members if m.role == OrganizationRole.OWNER)
            if owner_count <= 1:
                raise BadRequestException("Cannot demote the last OWNER of the organization")

        membership.role = payload.role
        if payload.custom_role_id is None:
            default_roles = await rbac_service.seed_default_roles_for_org(org.id)
            matched = default_roles.get(payload.role.value.lower())
            if matched:
                membership.custom_role_id = matched.id

    if payload.custom_role_id is not None:
        custom_role = await rbac_service.get_role_with_permissions(payload.custom_role_id)
        if not custom_role or custom_role.organization_id != org.id:
            raise BadRequestException("Invalid custom_role_id for this organization")
        membership.custom_role_id = custom_role.id
        if custom_role.slug.upper() in ("OWNER", "ADMIN", "MANAGER", "AGENT"):
            membership.role = OrganizationRole(custom_role.slug.upper())

    if payload.is_active is not None:
        if membership.user_id == current_user.id and not payload.is_active:
            raise BadRequestException("You cannot deactivate your own account")
        membership.user.is_active = payload.is_active

    await session.commit()
    await session.refresh(membership)
    return _to_member_response(membership)


@router.delete("/{id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_organization_member(
    user_id: uuid.UUID,
    org: Organization = Depends(require_org_admin),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Remove a user from this organization."""
    if user_id == current_user.id:
        raise BadRequestException("You cannot remove yourself from the organization")

    org_repo = OrganizationRepository(session)
    membership = await org_repo.get_member(org.id, user_id)
    if not membership:
        raise NotFoundException("Organization member not found")

    if membership.role == OrganizationRole.OWNER:
        all_members = await org_repo.list_members(org.id)
        owner_count = sum(1 for m in all_members if m.role == OrganizationRole.OWNER)
        if owner_count <= 1:
            raise BadRequestException("Cannot remove the last OWNER of the organization")

    await org_repo.remove_member(membership)
    await session.commit()
