"""Web Push (VAPID) delivery handler for background worker jobs."""

import asyncio
import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.models.base import utc_now
from app.repositories.notification_repository import NotificationRepository


def _send_webpush_sync(
    *,
    subscription_info: dict[str, Any],
    data: str,
    vapid_private_key: str,
    vapid_claims: dict[str, str],
) -> None:
    from pywebpush import webpush

    webpush(
        subscription_info=subscription_info,
        data=data,
        vapid_private_key=vapid_private_key,
        vapid_claims=vapid_claims,
        ttl=86400,
    )


async def handle_dispatch_web_push(
    session: AsyncSession,
    payload: dict[str, Any],
) -> None:
    """Deliver a Web Push notification to all active subscriptions for a user."""
    if not settings.VAPID_PRIVATE_KEY or not settings.VAPID_PUBLIC_KEY:
        logger.debug("VAPID keys not configured; skipping Web Push dispatch.")
        return

    try:
        org_id = uuid.UUID(str(payload["organization_id"]))
        user_id = uuid.UUID(str(payload["user_id"]))
    except (KeyError, ValueError, TypeError):
        logger.warning("Invalid DISPATCH_WEB_PUSH payload: %s", payload)
        return

    repo = NotificationRepository(session)
    subs = await repo.list_active_subscriptions(organization_id=org_id, user_id=user_id)
    if not subs:
        return

    push_body = json.dumps(
        {
            "id": payload.get("notification_id"),
            "type": payload.get("type"),
            "priority": payload.get("priority", "NORMAL"),
            "title": payload.get("title", "LeadFlow AI"),
            "body": payload.get("body", ""),
            "action_url": payload.get("action_url") or "/dashboard",
            "tag": payload.get("tag") or "leadflow-notification",
        }
    )
    vapid_claims = {"sub": settings.VAPID_SUBJECT}

    from pywebpush import WebPushException

    for sub in subs:
        sub_info = {
            "endpoint": sub.endpoint,
            "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
        }
        try:
            await asyncio.to_thread(
                _send_webpush_sync,
                subscription_info=sub_info,
                data=push_body,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims=vapid_claims,
            )
            sub.last_used_at = utc_now()
            sub.failure_count = 0
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in (404, 410):
                logger.info("Deactivating expired push subscription %s (HTTP %s)", sub.id, status_code)
                sub.is_active = False
            else:
                sub.failure_count += 1
                if sub.failure_count >= 10:
                    sub.is_active = False
                logger.warning(
                    "Web Push failed for subscription %s (status=%s, failures=%s): %s",
                    sub.id,
                    status_code,
                    sub.failure_count,
                    exc,
                )
        except Exception as exc:
            sub.failure_count += 1
            if sub.failure_count >= 10:
                sub.is_active = False
            logger.warning("Unexpected Web Push error for subscription %s: %s", sub.id, exc)

    await session.flush()
