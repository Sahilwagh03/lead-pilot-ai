"""Conversation and shared WhatsApp inbox API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import NotFoundException
from app.dependencies.auth import (
    ensure_org_record_access,
    require_authenticated,
    require_manager,
    resolve_org_scope,
)
from app.models.user import User
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.schemas.conversation import (
    ConversationAssignRequest,
    ConversationPauseRequest,
    ConversationResponse,
)
from app.schemas.message import MessageResponse, MessageSendRequest
from app.services.conversations.conversation_service import ConversationService

router = APIRouter(prefix="/conversations", tags=["Conversations & Inbox"])


@router.get("", response_model=list[ConversationResponse])
async def list_conversations(
    mode: str | None = Query(None, description="Filter by mode: AI_ACTIVE, HUMAN_ACTIVE, AI_PAUSED"),
    assigned_agent_id: uuid.UUID | None = Query(None, description="Filter by assigned agent"),
    organization_id: uuid.UUID | None = Query(None, description="Filter by organization ID"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[ConversationResponse]:
    """List conversations with mode filter and pagination."""
    org_scope = await resolve_org_scope(organization_id, current_user, session)
    conv_repo = ConversationRepository(session)
    conversations, _ = await conv_repo.list_conversations_filtered(
        mode=mode,
        assigned_agent_id=assigned_agent_id,
        organization_id=org_scope,
        limit=limit,
        offset=offset,
    )
    return [ConversationResponse.model_validate(c) for c in conversations]


@router.get("/{id}", response_model=ConversationResponse)
async def get_conversation(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> ConversationResponse:
    """Get single conversation by ID."""
    conv_repo = ConversationRepository(session)
    conv = await conv_repo.get_by_id(id)
    if not conv:
        raise NotFoundException("Conversation not found")
    await ensure_org_record_access(conv.organization_id, current_user, session)
    return ConversationResponse.model_validate(conv)


@router.get("/{id}/messages", response_model=list[MessageResponse])
async def list_messages(
    id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> list[MessageResponse]:
    """Get message history for a conversation in chronological order."""
    conv_repo = ConversationRepository(session)
    conv = await conv_repo.get_by_id(id)
    if not conv:
        raise NotFoundException("Conversation not found")
    await ensure_org_record_access(conv.organization_id, current_user, session)
    msg_repo = MessageRepository(session)
    messages = await msg_repo.list_recent_messages(conversation_id=id, limit=limit)
    return [MessageResponse.model_validate(m) for m in messages]


@router.post("/{id}/messages", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def send_manual_message(
    id: uuid.UUID,
    payload: MessageSendRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> MessageResponse:
    """Send a manual WhatsApp message to customer (shifts mode to HUMAN_ACTIVE)."""
    conv_service = ConversationService(session)
    msg = await conv_service.send_manual_agent_message(
        conversation_id=id,
        sender=current_user,
        content=payload.content,
        template_name=payload.template_name,
        template_language=payload.template_language,
        template_variables=payload.template_variables,
    )
    return MessageResponse.model_validate(msg)


@router.post("/{id}/pause-ai", response_model=ConversationResponse)
async def pause_ai(
    id: uuid.UUID,
    payload: ConversationPauseRequest | None = None,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> ConversationResponse:
    """Pause AI automated responses on this conversation."""
    conv_service = ConversationService(session)
    duration = payload.duration_minutes if payload else None
    conv = await conv_service.pause_ai(conversation_id=id, duration_minutes=duration)
    await session.commit()
    return ConversationResponse.model_validate(conv)


@router.post("/{id}/resume-ai", response_model=ConversationResponse)
async def resume_ai(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> ConversationResponse:
    """Resume automated AI replies on this conversation."""
    conv_service = ConversationService(session)
    conv = await conv_service.resume_ai(conversation_id=id)
    await session.commit()
    return ConversationResponse.model_validate(conv)


@router.post("/{id}/assign", response_model=ConversationResponse)
async def assign_conversation(
    id: uuid.UUID,
    payload: ConversationAssignRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_manager),
) -> ConversationResponse:
    """Assign conversation to a human agent (Manager or Admin only)."""
    conv_service = ConversationService(session)
    conv = await conv_service.assign_agent(
        conversation_id=id,
        agent_id=payload.agent_id,
        assigned_by=current_user.id,
    )
    await session.commit()
    return ConversationResponse.model_validate(conv)
