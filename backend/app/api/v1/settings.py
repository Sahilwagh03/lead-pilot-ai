"""Business and AI automation settings endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.dependencies.auth import require_admin, require_authenticated
from app.models.user import User
from app.repositories.settings_repository import SettingsRepository
from app.schemas.settings import AutomationSettingsResponse, AutomationSettingsUpdate

router = APIRouter(prefix="/settings", tags=["Settings"])


@router.get("", response_model=AutomationSettingsResponse)
async def get_settings(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> AutomationSettingsResponse:
    """Get current business and automation settings."""
    settings_repo = SettingsRepository(session)
    record = await settings_repo.get_or_create_settings()
    return AutomationSettingsResponse.model_validate(record)


@router.patch("", response_model=AutomationSettingsResponse)
async def update_settings(
    payload: AutomationSettingsUpdate,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_admin),
) -> AutomationSettingsResponse:
    """Update automation parameters and business info (Admin only)."""
    settings_repo = SettingsRepository(session)
    update_data = payload.model_dump(exclude_unset=True)
    record = await settings_repo.update_settings(update_data)
    await session.commit()
    await session.refresh(record)
    return AutomationSettingsResponse.model_validate(record)
