"""RBAC REST API endpoints for permissions and per-organization roles."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.dependencies.auth import require_authenticated
from app.models.organization import OrganizationRole
from app.models.rbac import Permission, Role, RolePermission
from app.models.user import User
from app.schemas.rbac import (
    PermissionCreate,
    PermissionResponse,
    RoleCreate,
    RoleResponse,
    RoleUpdate,
)
from app.services.rbac.service import RBACService

router = APIRouter(prefix="/rbac", tags=["RBAC & Permissions"])


def _to_role_response(role: Role) -> RoleResponse:
    perms = [
        PermissionResponse.model_validate(link.permission)
        for link in (role.permission_links or [])
        if link.permission
    ]
    return RoleResponse(
        id=role.id,
        organization_id=role.organization_id,
        name=role.name,
        slug=role.slug,
        description=role.description,
        is_system=role.is_system,
        permissions=perms,
        created_at=role.created_at,
    )


@router.get("/permissions", response_model=list[PermissionResponse])
async def list_permissions(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> list[PermissionResponse]:
    """List built-in permissions and custom permissions for the organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    service = RBACService(session)
    await service.ensure_permissions_seeded()
    await session.commit()
    perms = (
        await session.execute(
            select(Permission)
            .where(or_(Permission.organization_id.is_(None), Permission.organization_id == target_org_id))
            .order_by(Permission.category, Permission.code)
        )
    ).scalars().all()
    return [PermissionResponse.model_validate(p) for p in perms]


@router.post("/permissions", response_model=PermissionResponse, status_code=status.HTTP_201_CREATED)
async def create_permission(
    payload: PermissionCreate,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> PermissionResponse:
    """Create a custom permission for the organization (Org OWNER/ADMIN)."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN]
    )
    code_clean = payload.code.lower().strip()
    existing = (
        await session.execute(
            select(Permission).where(
                or_(Permission.organization_id.is_(None), Permission.organization_id == target_org_id),
                Permission.code == code_clean,
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise ConflictException(f"Permission '{code_clean}' already exists")

    perm = Permission(
        organization_id=target_org_id,
        code=code_clean,
        name=payload.name.strip(),
        description=payload.description,
        category=payload.category.upper().strip(),
    )
    session.add(perm)
    await session.commit()
    await session.refresh(perm)
    return PermissionResponse.model_validate(perm)


@router.delete("/permissions/{permission_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_permission(
    permission_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a custom organization permission (built-in permissions cannot be deleted)."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN]
    )
    perm = (await session.execute(select(Permission).where(Permission.id == permission_id))).scalar_one_or_none()
    if not perm or (perm.organization_id is not None and perm.organization_id != target_org_id):
        raise NotFoundException("Permission not found")
    if perm.organization_id is None:
        raise BadRequestException("Cannot delete built-in platform permissions")

    await session.delete(perm)
    await session.commit()


@router.get("/roles", response_model=list[RoleResponse])
async def list_roles(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> list[RoleResponse]:
    """List roles and their assigned permissions for an organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    service = RBACService(session)
    await service.seed_default_roles_for_org(target_org_id)
    await session.commit()

    roles = (
        await session.execute(
            select(Role)
            .options(selectinload(Role.permission_links).selectinload(RolePermission.permission))
            .where(Role.organization_id == target_org_id)
            .order_by(Role.is_system.desc(), Role.created_at.asc())
        )
    ).scalars().all()
    return [_to_role_response(r) for r in roles]


@router.post("/roles", response_model=RoleResponse, status_code=status.HTTP_201_CREATED)
async def create_role(
    payload: RoleCreate,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> RoleResponse:
    """Create a custom role with selected permissions for the organization."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN]
    )
    service = RBACService(session)
    slug = service.slugify(payload.name)

    existing = (
        await session.execute(
            select(Role).where(Role.organization_id == target_org_id, Role.slug == slug)
        )
    ).scalar_one_or_none()
    if existing:
        raise ConflictException(f"A role named '{payload.name}' already exists in this organization")

    role = Role(
        organization_id=target_org_id,
        name=payload.name.strip(),
        slug=slug,
        description=payload.description,
        is_system=False,
    )
    session.add(role)
    await session.flush()

    if payload.permission_ids:
        await service.set_role_permissions(role.id, payload.permission_ids)

    await session.commit()
    loaded = await service.get_role_with_permissions(role.id)
    return _to_role_response(loaded or role)


@router.patch("/roles/{role_id}", response_model=RoleResponse)
async def update_role(
    role_id: uuid.UUID,
    payload: RoleUpdate,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> RoleResponse:
    """Update a role's name, description, or assigned permissions."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN]
    )
    service = RBACService(session)
    role = await service.get_role_with_permissions(role_id)
    if not role or role.organization_id != target_org_id:
        raise NotFoundException("Role not found")

    if payload.name is not None:
        if role.is_system and payload.name.strip().lower() != role.name.lower():
            raise BadRequestException("Cannot rename built-in system roles")
        role.name = payload.name.strip()

    if payload.description is not None:
        role.description = payload.description

    if payload.permission_ids is not None:
        await service.set_role_permissions(role.id, payload.permission_ids)

    await session.commit()
    refreshed = await service.get_role_with_permissions(role.id)
    return _to_role_response(refreshed or role)


@router.delete("/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_role(
    role_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a custom organization role."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session, [OrganizationRole.OWNER, OrganizationRole.ADMIN]
    )
    service = RBACService(session)
    role = await service.get_role_with_permissions(role_id)
    if not role or role.organization_id != target_org_id:
        raise NotFoundException("Role not found")
    if role.is_system:
        raise BadRequestException("Cannot delete built-in system roles")

    await session.delete(role)
    await session.commit()
