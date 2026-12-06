"""Agent and team management endpoints."""

import uuid

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import ConflictException, NotFoundException
from app.core.security import hash_password
from app.dependencies.auth import require_admin, require_authenticated
from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository
from app.schemas.auth import UserCreate, UserResponse

router = APIRouter(prefix="/agents", tags=["Agents"])


class AgentUpdate(BaseModel):
    name: str | None = None
    email: EmailStr | None = None
    role: UserRole | None = None
    is_active: bool | None = None
    password: str | None = Field(None, min_length=8)


@router.get("", response_model=list[UserResponse])
async def list_agents(
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[UserResponse]:
    """List all active human agents and managers."""
    user_repo = UserRepository(session)
    users = await user_repo.list_agents()
    return [UserResponse.model_validate(u) for u in users]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_agent(
    payload: UserCreate,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_admin),
) -> UserResponse:
    """Create a new human agent account (Admin only)."""
    user_repo = UserRepository(session)
    existing = await user_repo.get_by_email(payload.email)
    if existing:
        raise ConflictException(f"User with email '{payload.email}' already exists")

    new_user = User(
        name=payload.name.strip(),
        email=payload.email.lower().strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    await user_repo.create(new_user)
    await session.commit()
    await session.refresh(new_user)
    return UserResponse.model_validate(new_user)


@router.patch("/{id}", response_model=UserResponse)
async def update_agent(
    id: uuid.UUID,
    payload: AgentUpdate,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_admin),
) -> UserResponse:
    """Update agent role, status, or password (Admin only)."""
    user_repo = UserRepository(session)
    user = await user_repo.get_by_id(id)
    if not user:
        raise NotFoundException("User not found")

    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.email is not None:
        user.email = payload.email.lower().strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password:
        user.password_hash = hash_password(payload.password)

    await session.commit()
    await session.refresh(user)
    return UserResponse.model_validate(user)


class TestChatTurn(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class TestChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    use_draft: bool = True
    history: list[TestChatTurn] = Field(default_factory=list)


class TestChatResponse(BaseModel):
    reply: str
    detected_language: str
    intent: str
    interested_service: str | None = None
    budget_min: float | None = None
    budget_max: float | None = None
    timeline: str | None = None
    suggested_tags: list[str] = Field(default_factory=list)
    human_handoff_requested: bool = False
    confidence: float
    playbook_version_used: int
    system_instruction_preview: str


@router.post("/test-chat", response_model=TestChatResponse)
async def preview_ai_agent(
    payload: TestChatRequest,
    organization_id: uuid.UUID | None = None,
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> TestChatResponse:
    """Safely test and preview AI agent replies against draft or active playbook (No WhatsApp dispatch)."""
    from app.api.v1.playbook import _resolve_authorized_org_id
    from app.services.ai.client import GeminiAIClient
    from app.services.ai.context_builder import RuntimeContext
    from app.services.playbook.compiler import PromptCompilerService
    from app.services.playbook.service import PlaybookService

    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    pb_service = PlaybookService(session)
    pb = await pb_service.get_or_initialize_playbook(target_org_id)

    version = None
    if payload.use_draft:
        version = await pb_service.repo.get_draft_version(pb.id)
    if not version:
        version = await pb_service.repo.get_active_version(pb.id)
    if not version:
        raise NotFoundException("No active or draft playbook version found for preview.")

    # Compile simulated runtime context
    simulated_ctx = RuntimeContext(
        organization_id=target_org_id,
        conversation_id=uuid.uuid4(),
        lead_id=uuid.uuid4(),
        lead_name="Preview Tester",
        phone="+919999999999",
        existing_tags=[],
        qualification={},
        conversation_summary=None,
        confirmed_facts=[],
        history=[{"role": t.role, "content": t.content} for t in payload.history],
        latest_customer_message=payload.message,
    )

    ai_client = GeminiAIClient()
    analysis, metrics = await ai_client.generate_with_playbook(
        runtime_context=simulated_ctx,
        playbook_version=version,
        allowed_tags=["Website", "Ads", "High Intent"],
    )

    compiled_prompt = PromptCompilerService.compile_system_prompt(version)

    return TestChatResponse(
        reply=analysis.reply,
        detected_language=analysis.detected_language,
        intent=analysis.intent,
        interested_service=analysis.interested_service,
        budget_min=analysis.budget_min,
        budget_max=analysis.budget_max,
        timeline=analysis.timeline,
        suggested_tags=analysis.suggested_tags,
        human_handoff_requested=analysis.human_handoff_requested,
        confidence=analysis.confidence,
        playbook_version_used=version.version_number,
        system_instruction_preview=compiled_prompt[:300] + "...",
    )

