"""AI Agent Onboarding Assistant REST APIs."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.dependencies.auth import require_authenticated
from app.models.user import User
from app.schemas.knowledge_import import (
    PlainLanguageExtractRequest,
    PlainLanguageExtractResponse,
)
from app.services.ai.onboarding_assistant import OnboardingAssistantService

router = APIRouter(prefix="/agent-setup", tags=["AI Agent Setup"])


@router.post("/extract", response_model=PlainLanguageExtractResponse, status_code=status.HTTP_200_OK)
async def extract_from_description(
    payload: PlainLanguageExtractRequest,
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> PlainLanguageExtractResponse:
    """Extract a structured Playbook configuration draft from a plain-language business description."""
    result = await OnboardingAssistantService.extract_playbook_draft(payload.description)
    return result
