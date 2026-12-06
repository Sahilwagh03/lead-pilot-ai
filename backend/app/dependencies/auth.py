"""Authentication dependencies and role-based access control guards."""

import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import ForbiddenException, NotFoundException, UnauthorizedException
from app.core.security import decode_token
from app.models.organization import Organization, OrganizationRole
from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository

security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    """Extract and validate JWT Bearer token, returning the authenticated User."""
    if not credentials or not credentials.credentials:
        raise UnauthorizedException("Authentication credentials were not provided")

    token = credentials.credentials
    payload = decode_token(token)

    if payload.get("type") != "access":
        raise UnauthorizedException("Invalid token type. Access token required")

    jti = payload.get("jti")
    user_id_str = payload.get("sub")
    if not user_id_str:
        raise UnauthorizedException("Token missing subject identifier")

    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        raise UnauthorizedException("Invalid user identifier format in token")

    user_repo = UserRepository(session)
    if jti and await user_repo.is_token_revoked(jti):
        raise UnauthorizedException("Token has been revoked")

    user = await user_repo.get_by_id(user_id)
    if not user:
        raise UnauthorizedException("User account not found")

    if not user.is_active:
        raise UnauthorizedException("User account is inactive")

    return user


class RoleChecker:
    """Dependency that enforces required user roles."""

    def __init__(self, allowed_roles: list[UserRole]):
        self.allowed_roles = allowed_roles

    def __call__(self, current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in self.allowed_roles:
            raise ForbiddenException(
                f"User role '{current_user.role.value}' is not authorized to access this resource. "
                f"Required one of: {[r.value for r in self.allowed_roles]}"
            )
        return current_user


require_admin = RoleChecker([UserRole.ADMIN])
require_manager = RoleChecker([UserRole.ADMIN, UserRole.MANAGER])
require_authenticated = RoleChecker([UserRole.ADMIN, UserRole.MANAGER, UserRole.AGENT])


class OrgAccessChecker:
    """Dependency that checks if the current user belongs to the requested organization and has the required role."""

    def __init__(self, allowed_roles: list[OrganizationRole] | None = None):
        self.allowed_roles = allowed_roles

    async def __call__(
        self,
        id: uuid.UUID,
        current_user: User = Depends(get_current_user),
        session: AsyncSession = Depends(get_db_session),
    ) -> Organization:
        from app.repositories.organization_repository import OrganizationRepository
        org_repo = OrganizationRepository(session)
        org = await org_repo.get_by_id(id)
        if not org:
            raise NotFoundException("Organization not found")

        # Global system ADMIN has access across all organizations
        if current_user.role == UserRole.ADMIN:
            return org

        role = await org_repo.get_user_role(organization_id=id, user_id=current_user.id)
        if not role:
            raise ForbiddenException("You are not a member of this organization")

        if self.allowed_roles and role not in self.allowed_roles:
            raise ForbiddenException(
                f"Your organization role '{role.value}' is not authorized. Required: {[r.value for r in self.allowed_roles]}"
            )

        return org


require_org_member = OrgAccessChecker()
require_org_admin = OrgAccessChecker([OrganizationRole.OWNER, OrganizationRole.ADMIN])
require_org_owner = OrgAccessChecker([OrganizationRole.OWNER])


async def resolve_org_scope(
    organization_id: uuid.UUID | None,
    current_user: User,
    session: AsyncSession,
) -> uuid.UUID | None:
    """Resolve organization scope for CRM queries.

    - Global SuperAdmin (UserRole.ADMIN) can pass a specific organization_id or omit it for all-orgs view.
    - Non-SuperAdmin users are strictly restricted to organizations they belong to.
    """
    from app.repositories.organization_repository import OrganizationRepository

    org_repo = OrganizationRepository(session)
    if organization_id is not None:
        if current_user.role == UserRole.ADMIN:
            return organization_id
        role = await org_repo.get_user_role(organization_id=organization_id, user_id=current_user.id)
        if not role:
            raise ForbiddenException("You are not a member of this organization")
        return organization_id

    if current_user.role == UserRole.ADMIN:
        return None

    user_orgs = await org_repo.list_for_user(current_user.id)
    if not user_orgs:
        raise ForbiddenException("No organization membership found for your account")
    return user_orgs[0].id


async def ensure_org_record_access(
    record_org_id: uuid.UUID | None,
    current_user: User,
    session: AsyncSession,
) -> None:
    """Ensure the user has access to a record belonging to record_org_id."""
    if current_user.role == UserRole.ADMIN or record_org_id is None:
        return
    from app.repositories.organization_repository import OrganizationRepository

    org_repo = OrganizationRepository(session)
    role = await org_repo.get_user_role(organization_id=record_org_id, user_id=current_user.id)
    if not role:
        raise ForbiddenException("You do not have access to this organization's records")
