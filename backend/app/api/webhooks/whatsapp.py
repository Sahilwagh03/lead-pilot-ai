"""Official Meta WhatsApp Business Cloud API Webhook Endpoints."""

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
from app.models.organization import WhatsAppChannel
from app.repositories.job_repository import JobRepository
from app.repositories.webhook_repository import WebhookRepository
from app.services.whatsapp.signature import verify_meta_signature

router = APIRouter(prefix="/webhooks", tags=["WhatsApp Webhook"])


@router.get("/whatsapp")
async def verify_webhook(
    hub_mode: str | None = Query(None, alias="hub.mode"),
    hub_verify_token: str | None = Query(None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(None, alias="hub.challenge"),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Meta webhook verification handshake (GET /webhooks/whatsapp)."""
    logger.info("Webhook verification request received. Mode: %s", hub_mode)

    if hub_mode == "subscribe" and hub_verify_token:
        if hub_verify_token == settings.WHATSAPP_VERIFY_TOKEN:
            logger.info("Webhook verification succeeded.")
            return Response(content=hub_challenge or "", media_type="text/plain", status_code=status.HTTP_200_OK)
        channel_match = (
            await session.execute(
                select(WhatsAppChannel).where(WhatsAppChannel.verify_token == hub_verify_token).limit(1)
            )
        ).scalar_one_or_none()
        if channel_match:
            logger.info("Webhook verification succeeded via organization channel verify_token.")
            return Response(content=hub_challenge or "", media_type="text/plain", status_code=status.HTTP_200_OK)

    logger.warning("Webhook verification failed: token mismatch or invalid mode")
    raise ForbiddenException("Invalid verification token or mode")


@router.post("/whatsapp", status_code=status.HTTP_200_OK)
async def receive_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(None, alias="X-Hub-Signature-256"),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Receive, validate and durably enqueue incoming WhatsApp webhook events."""
    raw_body = await request.body()

    # 1. Parse JSON payload safely first so we can check per-channel app_secret if needed
    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except Exception as exc:
        logger.error("Failed to parse webhook JSON payload: %s", exc)
        return {"status": "ignored", "reason": "invalid_json"}

    # 2. Validate Meta HMAC-SHA256 signature (global app_secret or channel app_secret)
    if not settings.DEBUG or x_hub_signature_256:
        sig_ok = verify_meta_signature(raw_body, x_hub_signature_256)
        if not sig_ok:
            pn_id: str | None = None
            for entry in payload.get("entry", []):
                for change in entry.get("changes", []):
                    meta_pn = change.get("value", {}).get("metadata", {}).get("phone_number_id")
                    if meta_pn:
                        pn_id = str(meta_pn)
                        break
                if pn_id:
                    break
            if pn_id:
                ch = (
                    await session.execute(
                        select(WhatsAppChannel).where(WhatsAppChannel.phone_number_id == pn_id)
                    )
                ).scalar_one_or_none()
                if ch and ch.app_secret:
                    sig_ok = verify_meta_signature(raw_body, x_hub_signature_256, app_secret=ch.app_secret)
        if not sig_ok:
            raise UnauthorizedException("Invalid Meta webhook HMAC signature")

    if payload.get("object") != "whatsapp_business_account":
        logger.info("Ignoring non-WhatsApp webhook object: %s", payload.get("object"))
        return {"status": "ignored", "reason": "unsupported_object"}

    # 3. Deterministic event deduplication key
    event_id = None
    event_type = "UNKNOWN"

    entries = payload.get("entry", [])
    for entry in entries:
        for change in entry.get("changes", []):
            val = change.get("value", {})
            messages = val.get("messages", [])
            statuses = val.get("statuses", [])

            if messages:
                event_type = "WHATSAPP_MESSAGE"
                event_id = f"msg_{messages[0].get('id')}"
                break
            elif statuses:
                event_type = "WHATSAPP_STATUS"
                event_id = f"status_{statuses[0].get('id')}_{statuses[0].get('status')}"
                break

    if not event_id:
        # Fallback to SHA256 hash of payload
        event_id = f"payload_{hashlib.sha256(raw_body).hexdigest()}"

    # 4. Check idempotency in database
    webhook_repo = WebhookRepository(session)
    event, is_new = await webhook_repo.record_event(
        event_id=event_id,
        event_type=event_type,
        payload=payload,
    )

    if not is_new:
        logger.info("Duplicate webhook event '%s' ignored", event_id)
        return {"status": "accepted", "duplicate": True}

    # 5. Enqueue background job for durable processing
    job_repo = JobRepository(session)
    await job_repo.enqueue(
        job_type=f"PROCESS_{event_type}",
        payload={"event_id": event_id, "payload": payload},
        max_attempts=settings.WORKER_MAX_RETRIES,
    )

    await session.commit()
    logger.info("Webhook event '%s' durably enqueued", event_id)

    return {"status": "accepted", "event_id": event_id}
