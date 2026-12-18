"""Notification emission, recipient resolution, and delivery orchestration."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.jobs.types import JobType
from app.models.notification import (
    Notification,
    NotificationPriority,
    NotificationType,
)
from app.models.organization import OrganizationRole, OrganizationUser
from app.models.user import User
from app.repositories.job_repository import JobRepository
from app.repositories.notification_repository import NotificationRepository


def _is_in_quiet_hours(quiet_hours: dict[str, Any] | None) -> bool:
    """Return True if current local time falls inside configured quiet hours."""
    if not quiet_hours or not quiet_hours.get("enabled"):
        return False
    try:
        tz_name = str(quiet_hours.get("timezone") or "Asia/Kolkata")
        now_local = datetime.now(UTC).astimezone(ZoneInfo(tz_name)).time()
        start_h, start_m = map(int, str(quiet_hours.get("start", "22:00")).split(":"))
        end_h, end_m = map(int, str(quiet_hours.get("end", "08:00")).split(":"))
        start_t = now_local.replace(hour=start_h, minute=start_m, second=0, microsecond=0)
        end_t = now_local.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
        if start_t <= end_t:
            return start_t <= now_local <= end_t
        # Overnight window (e.g., 22:00 -> 08:00)
        return now_local >= start_t or now_local <= end_t
    except Exception:
        return False


class NotificationService:
    """Service for persisting notifications, notifying SSE listeners, and queuing Web Push."""

    @staticmethod
    async def resolve_org_manager_ids(
        session: AsyncSession,
        organization_id: uuid.UUID,
    ) -> list[uuid.UUID]:
        """Return active OWNER, ADMIN, and MANAGER user IDs for an organization."""
        stmt = (
            select(OrganizationUser.user_id)
            .join(User, User.id == OrganizationUser.user_id)
            .where(
                OrganizationUser.organization_id == organization_id,
                OrganizationUser.role.in_(
                    [
                        OrganizationRole.OWNER,
                        OrganizationRole.ADMIN,
                        OrganizationRole.MANAGER,
                    ]
                ),
                User.is_active.is_(True),
            )
        )
        return list((await session.execute(stmt)).scalars().all())

    @classmethod
    async def emit(
        cls,
        session: AsyncSession,
        *,
        organization_id: uuid.UUID,
        type: NotificationType | str,
        title: str,
        body: str,
        priority: NotificationPriority | str = NotificationPriority.NORMAL,
        recipient_user_ids: list[uuid.UUID] | None = None,
        exclude_user_id: uuid.UUID | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        action_url: str | None = None,
        dedup_key: str | None = None,
        dedup_window_seconds: int = 60,
        metadata: dict[str, Any] | None = None,
    ) -> list[Notification]:
        """Create notifications for resolved recipients and trigger real-time/push delivery."""
        type_str = type.value if isinstance(type, NotificationType) else str(type)
        priority_str = (
            priority.value if isinstance(priority, NotificationPriority) else str(priority)
        )

        if recipient_user_ids is None:
            targets = await cls.resolve_org_manager_ids(session, organization_id)
        else:
            targets = list(dict.fromkeys(recipient_user_ids))

        if exclude_user_id is not None:
            targets = [uid for uid in targets if uid != exclude_user_id]

        if not targets:
            return []

        repo = NotificationRepository(session)
        job_repo = JobRepository(session)
        created: list[Notification] = []

        for user_id in targets:
            if dedup_key and await repo.has_recent_dedup(
                organization_id=organization_id,
                user_id=user_id,
                dedup_key=dedup_key,
                window_seconds=dedup_window_seconds,
            ):
                continue

            prefs = await repo.get_or_create_preferences(
                organization_id=organization_id,
                user_id=user_id,
            )
            if type_str in (prefs.muted_types or []):
                continue

            if not prefs.in_app_enabled and not prefs.push_enabled:
                continue

            notif: Notification | None = None
            if prefs.in_app_enabled:
                notif = Notification(
                    organization_id=organization_id,
                    user_id=user_id,
                    type=type_str,
                    priority=priority_str,
                    title=title[:160],
                    body=body,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    action_url=action_url,
                    dedup_key=dedup_key,
                    metadata_json=metadata or {},
                )
                session.add(notif)
                await session.flush()
                created.append(notif)
                await cls._pg_notify_safe(session, notif)

            in_quiet = _is_in_quiet_hours(prefs.quiet_hours)
            allow_push = prefs.push_enabled and (
                not in_quiet or priority_str == NotificationPriority.URGENT.value
            )
            if allow_push and await repo.has_active_subscriptions(
                organization_id=organization_id,
                user_id=user_id,
            ):
                await job_repo.enqueue(
                    job_type=JobType.DISPATCH_WEB_PUSH,
                    payload={
                        "notification_id": str(notif.id) if notif else None,
                        "organization_id": str(organization_id),
                        "user_id": str(user_id),
                        "type": type_str,
                        "priority": priority_str,
                        "title": title[:160],
                        "body": body,
                        "action_url": action_url,
                        "tag": dedup_key or (f"{entity_type}-{entity_id}" if entity_id else type_str),
                    },
                )

        return created

    @staticmethod
    def _serialize_notification(notif: Notification) -> dict[str, Any]:
        return {
            "id": str(notif.id),
            "organization_id": str(notif.organization_id),
            "user_id": str(notif.user_id),
            "type": notif.type,
            "priority": notif.priority,
            "title": notif.title,
            "body": notif.body,
            "entity_type": notif.entity_type,
            "entity_id": notif.entity_id,
            "action_url": notif.action_url,
            "metadata": notif.metadata_json,
            "is_read": notif.is_read,
            "read_at": notif.read_at.isoformat() if notif.read_at else None,
            "created_at": notif.created_at.isoformat(),
        }

    @classmethod
    async def _pg_notify_safe(cls, session: AsyncSession, notif: Notification) -> None:
        """Emit PostgreSQL NOTIFY for SSE fan-out, or local publish on non-PostgreSQL."""
        try:
            payload_dict = cls._serialize_notification(notif)
            bind = session.get_bind()
            if bind is None or bind.dialect.name != "postgresql":
                from app.services.notifications.sse_manager import sse_manager

                sse_manager.publish_local(payload_dict)
                return

            await session.execute(
                text("SELECT pg_notify('notification_events', :payload)"),
                {"payload": json.dumps(payload_dict)},
            )
        except Exception as exc:
            logger.warning("Failed to emit pg_notify for notification %s: %s", notif.id, exc)
