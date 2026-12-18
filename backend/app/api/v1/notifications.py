"""Notification feed, preferences, and push subscription endpoints."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import ForbiddenException, NotFoundException, UnauthorizedException
from app.core.security import decode_token
from app.dependencies.auth import require_authenticated, resolve_org_scope
from app.models.notification import Notification, NotificationPriority, NotificationType
from app.models.user import User
from app.repositories.notification_repository import NotificationRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.notification import (
    MarkAllReadResponse,
    NotificationListResponse,
    NotificationPreferenceResponse,
    NotificationPreferenceUpdate,
    NotificationResponse,
    PushSubscriptionCreate,
    PushSubscriptionDelete,
    PushSubscriptionResponse,
    StreamTicketResponse,
    TestNotificationResponse,
    UnreadCountResponse,
)
from app.services.notifications import NotificationService, sse_manager

router = APIRouter(prefix="/notifications", tags=["Notifications"])


async def _resolve_org_id(
    organization_id: uuid.UUID | None,
    current_user: User,
    session: AsyncSession,
) -> uuid.UUID:
    org_id = await resolve_org_scope(organization_id, current_user, session)
    if org_id is not None:
        return org_id

    org_repo = OrganizationRepository(session)
    user_orgs = await org_repo.list_for_user(current_user.id)
    if user_orgs:
        return user_orgs[0].id
    raise ForbiddenException("No organization membership found for your account")


@router.get("", response_model=NotificationListResponse)
async def list_notifications(
    unread_only: bool = Query(False, description="Only return unread notifications"),
    type: str | None = Query(None, description="Filter by notification type"),
    organization_id: uuid.UUID | None = Query(None, description="Organization ID"),
    limit: int = Query(30, ge=1, le=100),
    cursor: datetime | None = Query(None, description="ISO timestamp cursor for pagination"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> NotificationListResponse:
    """List notifications for the authenticated user in the active organization."""
    org_id = await _resolve_org_id(organization_id, current_user, session)
    repo = NotificationRepository(session)
    items, next_cursor = await repo.list_for_user(
        organization_id=org_id,
        user_id=current_user.id,
        unread_only=unread_only,
        notification_type=type,
        limit=limit,
        cursor=cursor,
    )
    unread_count = await repo.count_unread(organization_id=org_id, user_id=current_user.id)
    return NotificationListResponse(
        items=[NotificationResponse.model_validate(item) for item in items],
        next_cursor=next_cursor,
        unread_count=unread_count,
    )


@router.get("/unread-count", response_model=UnreadCountResponse)
async def get_unread_count(
    organization_id: uuid.UUID | None = Query(None, description="Organization ID"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> UnreadCountResponse:
    """Get unread notification count for the header badge."""
    org_id = await _resolve_org_id(organization_id, current_user, session)
    repo = NotificationRepository(session)
    count = await repo.count_unread(organization_id=org_id, user_id=current_user.id)
    return UnreadCountResponse(unread_count=count)


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None, description="Organization ID"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> NotificationResponse:
    """Mark a single notification as read."""
    org_id = await _resolve_org_id(organization_id, current_user, session)
    repo = NotificationRepository(session)
    record = await repo.mark_read(
        notification_id=notification_id,
        organization_id=org_id,
        user_id=current_user.id,
    )
    if record is None:
        raise NotFoundException("Notification not found")
    await session.commit()
    return NotificationResponse.model_validate(record)


@router.post("/read-all", response_model=MarkAllReadResponse)
async def mark_all_notifications_read(
    organization_id: uuid.UUID | None = Query(None, description="Organization ID"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> MarkAllReadResponse:
    """Mark all unread notifications as read for the current user."""
    org_id = await _resolve_org_id(organization_id, current_user, session)
    repo = NotificationRepository(session)
    updated_count = await repo.mark_all_read(
        organization_id=org_id,
        user_id=current_user.id,
    )
    await session.commit()
    return MarkAllReadResponse(updated_count=updated_count)


@router.post(
    "/push-subscriptions",
    response_model=PushSubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_push_subscription(
    payload: PushSubscriptionCreate,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> PushSubscriptionResponse:
    """Register or refresh a browser Web Push subscription for the current user."""
    org_id = await _resolve_org_id(payload.organization_id, current_user, session)
    repo = NotificationRepository(session)
    sub = await repo.upsert_push_subscription(
        organization_id=org_id,
        user_id=current_user.id,
        endpoint=payload.endpoint,
        p256dh=payload.keys.p256dh,
        auth=payload.keys.auth,
        user_agent=payload.user_agent,
    )
    await session.commit()
    return PushSubscriptionResponse.model_validate(sub)


@router.delete("/push-subscriptions", status_code=status.HTTP_204_NO_CONTENT)
async def unregister_push_subscription(
    payload: PushSubscriptionDelete,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> None:
    """Deactivate a browser Web Push subscription for the current user."""
    repo = NotificationRepository(session)
    await repo.deactivate_push_subscription(
        endpoint=payload.endpoint,
        user_id=current_user.id,
    )
    await session.commit()


@router.get("/preferences", response_model=NotificationPreferenceResponse)
async def get_notification_preferences(
    organization_id: uuid.UUID | None = Query(None, description="Organization ID"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> NotificationPreferenceResponse:
    """Get notification preferences for the current user."""
    org_id = await _resolve_org_id(organization_id, current_user, session)
    repo = NotificationRepository(session)
    pref = await repo.get_or_create_preferences(
        organization_id=org_id,
        user_id=current_user.id,
    )
    await session.commit()
    return NotificationPreferenceResponse.model_validate(pref)


@router.put("/preferences", response_model=NotificationPreferenceResponse)
async def update_notification_preferences(
    payload: NotificationPreferenceUpdate,
    organization_id: uuid.UUID | None = Query(None, description="Organization ID"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> NotificationPreferenceResponse:
    """Update notification preferences for the current user."""
    org_id = await _resolve_org_id(organization_id, current_user, session)
    updates = payload.model_dump(exclude_unset=True)
    if "muted_types" in updates and updates["muted_types"] is not None:
        updates["muted_types"] = [
            t.value if isinstance(t, NotificationType) else str(t)
            for t in updates["muted_types"]
        ]
    repo = NotificationRepository(session)
    pref = await repo.update_preferences(
        organization_id=org_id,
        user_id=current_user.id,
        updates=updates,
    )
    await session.commit()
    await session.refresh(pref)
    return NotificationPreferenceResponse.model_validate(pref)


@router.post("/test", response_model=TestNotificationResponse)
async def send_test_notification(
    organization_id: uuid.UUID | None = Query(None, description="Organization ID"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> TestNotificationResponse:
    """Emit a test notification to the current user."""
    org_id = await _resolve_org_id(organization_id, current_user, session)
    created = await NotificationService.emit(
        session,
        organization_id=org_id,
        type=NotificationType.SYSTEM_ALERT,
        priority=NotificationPriority.NORMAL,
        title="Test Notification",
        body="Your LeadFlow AI notification pipeline is working.",
        recipient_user_ids=[current_user.id],
        entity_type="system",
        action_url="/dashboard/settings",
    )
    await session.commit()
    return TestNotificationResponse(
        created_count=len(created),
        notification_id=created[0].id if created else None,
        priority=NotificationPriority.NORMAL.value,
    )


@router.post("/stream-ticket", response_model=StreamTicketResponse)
async def create_stream_ticket(
    organization_id: uuid.UUID | None = Query(None, description="Organization ID"),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_authenticated),
) -> StreamTicketResponse:
    """Issue a short-lived signed ticket for authenticating an EventSource SSE connection."""
    org_id = await _resolve_org_id(organization_id, current_user, session)
    ttl = settings.SSE_STREAM_TICKET_TTL_SECONDS
    now = datetime.now(UTC)
    payload = {
        "sub": str(current_user.id),
        "org_id": str(org_id),
        "type": "sse_ticket",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    ticket = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return StreamTicketResponse(ticket=ticket, expires_in_seconds=ttl)


@router.get("/stream")
async def stream_notifications(
    request: Request,
    ticket: str = Query(..., description="Short-lived SSE stream ticket"),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    session: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    """Server-Sent Events stream delivering real-time notifications for the authenticated user."""
    payload = decode_token(ticket)
    if payload.get("type") != "sse_ticket":
        raise UnauthorizedException("Invalid SSE ticket type")

    try:
        user_id = uuid.UUID(str(payload.get("sub")))
        org_id = uuid.UUID(str(payload.get("org_id")))
    except (ValueError, TypeError) as exc:
        raise UnauthorizedException("Invalid SSE ticket claims") from exc

    # Catch up missed notifications if Last-Event-ID is provided
    missed_payloads: list[dict] = []
    if last_event_id:
        try:
            last_uuid = uuid.UUID(last_event_id)
            ref_row = (
                await session.execute(
                    select(Notification.created_at).where(
                        Notification.id == last_uuid,
                        Notification.organization_id == org_id,
                        Notification.user_id == user_id,
                    )
                )
            ).scalar_one_or_none()
            if ref_row is not None:
                missed = (
                    await session.execute(
                        select(Notification)
                        .where(
                            Notification.organization_id == org_id,
                            Notification.user_id == user_id,
                            Notification.created_at > ref_row,
                        )
                        .order_by(Notification.created_at.asc())
                        .limit(50)
                    )
                ).scalars().all()
                missed_payloads = [
                    NotificationService._serialize_notification(item) for item in missed
                ]
        except ValueError:
            pass

    async def event_generator():
        queue = sse_manager.subscribe(org_id, user_id)
        try:
            yield ": connected\n\n"
            for missed_item in missed_payloads:
                yield f"id: {missed_item['id']}\nevent: notification\ndata: {json.dumps(missed_item)}\n\n"

            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=25.0)
                    yield f"id: {item['id']}\nevent: notification\ndata: {json.dumps(item)}\n\n"
                except TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            sse_manager.unsubscribe(org_id, user_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
