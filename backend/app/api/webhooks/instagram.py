"""Official Meta Instagram Business Messaging Webhook Endpoints."""

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.core.logging import logger
from app.models.organization import InstagramChannel
from app.repositories.job_repository import JobRepository
from app.repositories.webhook_repository import WebhookRepository
from app.services.whatsapp.signature import verify_meta_signature

router = APIRouter(prefix="/webhooks", tags=["Instagram Webhook"])


@router.get("/instagram")
async def verify_instagram_webhook(
    hub_mode: str | None = Query(None, alias="hub.mode"),
    hub_verify_token: str | None = Query(None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(None, alias="hub.challenge"),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Meta Instagram webhook verification handshake (GET /webhooks/instagram)."""
    logger.info("Instagram webhook verification request received. Mode: %s", hub_mode)

    if hub_mode == "subscribe" and hub_verify_token:
        if hub_verify_token == settings.INSTAGRAM_VERIFY_TOKEN:
            logger.info("Instagram webhook verification succeeded.")
            return Response(content=hub_challenge or "", media_type="text/plain", status_code=status.HTTP_200_OK)
        channel_match = (
            await session.execute(
                select(InstagramChannel)
                .where(InstagramChannel.verify_token == hub_verify_token)
                .limit(1)
            )
        ).scalar_one_or_none()
        if channel_match:
            logger.info("Instagram webhook verification succeeded via channel verify_token.")
            return Response(content=hub_challenge or "", media_type="text/plain", status_code=status.HTTP_200_OK)

    logger.warning("Instagram webhook verification failed: token mismatch or invalid mode")
    raise ForbiddenException("Invalid verification token or mode")


@router.post("/instagram", status_code=status.HTTP_200_OK)
async def receive_instagram_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(None, alias="X-Hub-Signature-256"),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Receive, validate and durably enqueue incoming Instagram DM & Message Request events."""
    raw_body = await request.body()

    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except Exception as exc:
        logger.error("Failed to parse Instagram webhook JSON payload: %s", exc)
        return {"status": "ignored", "reason": "invalid_json"}

    if not settings.DEBUG or x_hub_signature_256:
        if not verify_meta_signature(raw_body, x_hub_signature_256):
            logger.warning("Instagram webhook rejected due to invalid HMAC signature")
            raise UnauthorizedException("Invalid Meta webhook signature")

    if payload.get("object") != "instagram":
        return {"status": "ignored", "reason": "unsupported_object"}

    webhook_repo = WebhookRepository(session)
    job_repo = JobRepository(session)
    enqueued = 0

    for entry in payload.get("entry", []):
        ig_account_id = str(entry.get("id") or "").strip()
        for messaging_event in entry.get("messaging", []):
            msg_obj = messaging_event.get("message") or {}
            # Ignore echo messages sent by our own Instagram account
            if msg_obj.get("is_echo"):
                continue
            mid = msg_obj.get("mid")
            sender_id = str((messaging_event.get("sender") or {}).get("id") or "").strip()
            if not mid or not sender_id or sender_id == ig_account_id:
                continue

            event_key = f"ig_msg_{mid}"
            existing = await webhook_repo.get_by_event_key(event_key)
            if existing:
                continue

            event = await webhook_repo.create_event(
                event_key=event_key,
                payload_hash=hashlib.sha256(raw_body).hexdigest(),
                raw_payload=payload,
            )
            await job_repo.create_job(
                job_type="PROCESS_INSTAGRAM_MESSAGE",
                payload={
                    "webhook_event_id": str(event.id),
                    "event_key": event_key,
                    "instagram_account_id": ig_account_id,
                    "messaging_event": messaging_event,
                },
            )
            enqueued += 1

    await session.commit()
    return {"status": "ok", "enqueued": enqueued}
