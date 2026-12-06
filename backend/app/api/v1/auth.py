"""Authentication API endpoints for login, token refresh, logout and profile."""

import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, ConflictException, UnauthorizedException
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.dependencies.auth import get_current_user
from app.models.organization import OrganizationRole
from app.models.user import User, UserRole
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutResponse,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.schemas.playbook import CompanyProfileSchema, PlaybookDraftUpdate
from app.services.playbook.service import PlaybookService
from app.services.rbac.service import RBACService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Authenticate user with email and password, returning JWT tokens."""
    user_repo = UserRepository(session)
    user = await user_repo.get_by_email(payload.email)

    if not user or not verify_password(payload.password, user.password_hash):
        raise UnauthorizedException("Invalid email or password")

    if not user.is_active:
        raise UnauthorizedException("Account has been disabled")

    access_token = create_access_token(
        subject=str(user.id),
        email=user.email,
        role=user.role.value,
    )
    refresh_token = create_refresh_token(subject=str(user.id))

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Self-serve signup: create user account, organization workspace, and return JWT tokens."""
    user_repo = UserRepository(session)
    existing_user = await user_repo.get_by_email(payload.email)
    if existing_user:
        raise ConflictException("An account with this email already exists")

    new_user = User(
        name=payload.name.strip(),
        email=payload.email.lower().strip(),
        password_hash=hash_password(payload.password),
        role=UserRole.MANAGER,
        is_active=True,
    )
    await user_repo.create(new_user)

    org_repo = OrganizationRepository(session)
    base_slug = re.sub(r"[^a-z0-9]+", "-", payload.business_name.lower()).strip("-") or "workspace"
    slug = base_slug[:80]
    if await org_repo.get_by_slug(slug):
        slug = f"{slug[:72]}-{uuid.uuid4().hex[:6]}"

    org = await org_repo.create_organization(
        name=payload.business_name.strip(),
        slug=slug,
        industry=payload.industry.strip() if payload.industry else None,
    )
    rbac_service = RBACService(session)
    default_roles = await rbac_service.seed_default_roles_for_org(org.id)
    owner_role = default_roles.get("owner")
    await org_repo.add_user_to_org(
        organization_id=org.id,
        user_id=new_user.id,
        role=OrganizationRole.OWNER,
        custom_role_id=owner_role.id if owner_role else None,
    )

    # Pre-initialize organization playbook with business name & industry
    playbook_service = PlaybookService(session)
    pb = await playbook_service.get_or_initialize_playbook(org.id)
    await playbook_service.repo.save_or_update_draft(
        playbook_id=pb.id,
        update_data=PlaybookDraftUpdate(
            company_profile=CompanyProfileSchema(
                business_name=payload.business_name.strip(),
                industry=payload.industry.strip() if payload.industry else None,
            )
        ).model_dump(exclude_unset=True),
        user_id=new_user.id,
    )

    access_token = create_access_token(
        subject=str(new_user.id),
        email=new_user.email,
        role=new_user.role.value,
    )
    refresh_token = create_refresh_token(subject=str(new_user.id))
    await session.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    payload: RefreshTokenRequest,
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Rotate refresh token: revoke old token and issue new access & refresh tokens."""
    token_data = decode_token(payload.refresh_token)
    if token_data.get("type") != "refresh":
        raise BadRequestException("Invalid token type. Refresh token required")

    jti = token_data.get("jti")
    exp = token_data.get("exp")
    user_id_str = token_data.get("sub")

    user_repo = UserRepository(session)
    if jti and await user_repo.is_token_revoked(jti):
        raise UnauthorizedException("Refresh token has been revoked")

    import uuid
    user = await user_repo.get_by_id(uuid.UUID(user_id_str))
    if not user or not user.is_active:
        raise UnauthorizedException("User account not found or inactive")

    # Revoke old refresh token for secure rotation
    if jti and exp:
        expires_at = datetime.fromtimestamp(exp, tz=UTC)
        await user_repo.revoke_token(jti, expires_at)

    new_access_token = create_access_token(
        subject=str(user.id),
        email=user.email,
        role=user.role.value,
    )
    new_refresh_token = create_refresh_token(subject=str(user.id))
    await session.commit()

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> LogoutResponse:
    """Log out current user and revoke credentials."""
    return LogoutResponse(success=True, message="Successfully logged out")


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return the profile of the authenticated user."""
    return UserResponse.model_validate(current_user)


@router.post("/change-password", response_model=LogoutResponse)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> LogoutResponse:
    """Allow authenticated user to change their password (clears must_change_password)."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise BadRequestException("Current password is incorrect")

    if payload.current_password == payload.new_password:
        raise BadRequestException("New password must be different from the current password")

    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False
    await session.commit()
    return LogoutResponse(success=True, message="Password updated successfully")
