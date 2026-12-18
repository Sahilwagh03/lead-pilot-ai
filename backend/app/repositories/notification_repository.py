"""Repository for notifications, push subscriptions, and preferences."""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import utc_now
from app.models.notification import (
    Notification,
    NotificationPreference,
    PushSubscription,
)
from app.repositories.base import BaseRepository


class NotificationRepository(BaseRepository[Notification]):
    def __init__(self, session: AsyncSession):
        super().__init__(Notification, session)

    async def list_for_user(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        unread_only: bool = False,
        notification_type: str | None = None,
        limit: int = 30,
        cursor: datetime | None = None,
    ) -> tuple[list[Notification], str | None]:
        stmt = select(Notification).where(
            Notification.organization_id == organization_id,
            Notification.user_id == user_id,
        )
        if unread_only:
            stmt = stmt.where(Notification.is_read.is_(False))
        if notification_type:
            stmt = stmt.where(Notification.type == notification_type)
        if cursor is not None:
            stmt = stmt.where(Notification.created_at < cursor)

        stmt = stmt.order_by(Notification.created_at.desc()).limit(limit + 1)
        rows = list((await self.session.execute(stmt)).scalars().all())

        next_cursor: str | None = None
        if len(rows) > limit:
            rows = rows[:limit]
            next_cursor = rows[-1].created_at.isoformat()

        return rows, next_cursor

    async def count_unread(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> int:
        stmt = select(func.count(Notification.id)).where(
            Notification.organization_id == organization_id,
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        result = await self.session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def mark_read(
        self,
        *,
        notification_id: uuid.UUID,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Notification | None:
        stmt = select(Notification).where(
            Notification.id == notification_id,
            Notification.organization_id == organization_id,
            Notification.user_id == user_id,
        )
        record = (await self.session.execute(stmt)).scalar_one_or_none()
        if record is None:
            return None
        if not record.is_read:
            record.is_read = True
            record.read_at = utc_now()
            await self.session.flush()
        return record

    async def mark_all_read(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> int:
        now = utc_now()
        stmt = (
            update(Notification)
            .where(
                Notification.organization_id == organization_id,
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
            .values(is_read=True, read_at=now)
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return int(result.rowcount or 0)

    async def has_recent_dedup(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        dedup_key: str,
        window_seconds: int,
    ) -> bool:
        since = utc_now() - timedelta(seconds=window_seconds)
        stmt = (
            select(Notification.id)
            .where(
                Notification.organization_id == organization_id,
                Notification.user_id == user_id,
                Notification.dedup_key == dedup_key,
                Notification.created_at >= since,
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    async def delete_older_than(self, *, days: int) -> int:
        cutoff = utc_now() - timedelta(days=days)
        stmt = delete(Notification).where(
            Notification.is_read.is_(True),
            Notification.created_at < cutoff,
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return int(result.rowcount or 0)

    # --- Push Subscriptions ---

    async def upsert_push_subscription(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        endpoint: str,
        p256dh: str,
        auth: str,
        user_agent: str | None = None,
    ) -> PushSubscription:
        stmt = select(PushSubscription).where(PushSubscription.endpoint == endpoint)
        existing = (await self.session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            existing.organization_id = organization_id
            existing.user_id = user_id
            existing.p256dh = p256dh
            existing.auth = auth
            existing.user_agent = user_agent
            existing.is_active = True
            existing.failure_count = 0
            await self.session.flush()
            return existing

        sub = PushSubscription(
            organization_id=organization_id,
            user_id=user_id,
            endpoint=endpoint,
            p256dh=p256dh,
            auth=auth,
            user_agent=user_agent,
            is_active=True,
        )
        self.session.add(sub)
        await self.session.flush()
        return sub

    async def deactivate_push_subscription(
        self,
        *,
        endpoint: str,
        user_id: uuid.UUID,
    ) -> bool:
        stmt = (
            update(PushSubscription)
            .where(
                PushSubscription.endpoint == endpoint,
                PushSubscription.user_id == user_id,
            )
            .values(is_active=False)
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return bool(result.rowcount)

    async def list_active_subscriptions(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[PushSubscription]:
        stmt = select(PushSubscription).where(
            PushSubscription.organization_id == organization_id,
            PushSubscription.user_id == user_id,
            PushSubscription.is_active.is_(True),
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def has_active_subscriptions(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        stmt = (
            select(PushSubscription.id)
            .where(
                PushSubscription.organization_id == organization_id,
                PushSubscription.user_id == user_id,
                PushSubscription.is_active.is_(True),
            )
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    # --- Preferences ---

    async def get_or_create_preferences(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> NotificationPreference:
        stmt = select(NotificationPreference).where(
            NotificationPreference.organization_id == organization_id,
            NotificationPreference.user_id == user_id,
        )
        pref = (await self.session.execute(stmt)).scalar_one_or_none()
        if pref is not None:
            return pref

        pref = NotificationPreference(
            organization_id=organization_id,
            user_id=user_id,
        )
        self.session.add(pref)
        await self.session.flush()
        return pref

    async def update_preferences(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        updates: dict[str, Any],
    ) -> NotificationPreference:
        pref = await self.get_or_create_preferences(
            organization_id=organization_id,
            user_id=user_id,
        )
        for key, value in updates.items():
            if hasattr(pref, key):
                setattr(pref, key, value)
        await self.session.flush()
        return pref
