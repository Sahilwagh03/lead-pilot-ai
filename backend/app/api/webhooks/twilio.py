"""Twilio WhatsApp Webhook Endpoints for Inbound Messages and Delivery Status Callbacks."""

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import ForbiddenException
from app.core.logging import logger
from app.models.base import utc_now
from app.models.conversation import ConversationMode
from app.models.lead import LeadSource, LeadStatus
from app.models.message import DeliveryStatus, MessageDirection, MessageType, SenderType
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.job_repository import JobRepository
from app.repositories.lead_repository import LeadRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.outbound_repository import OutboundRepository
from app.repositories.webhook_repository import WebhookRepository
from app.services.twilio.validator import validate_twilio_signature
from app.services.twilio.webhook import parse_twilio_webhook_data

router = APIRouter(prefix="/webhooks/twilio", tags=["Twilio WhatsApp Webhook"])

TWIML_EMPTY_RESPONSE = '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'


def _build_twiml_response(content: str) -> Response:
    """Return XML response with exact 'text/xml' Content-Type header required by Twilio."""
    resp = Response(content=content, media_type=None)
    resp.headers["content-type"] = "text/xml"
    return resp


def _get_media_type_from_content_type(content_type: str | None) -> MessageType:
    if not content_type:
        return MessageType.TEXT
    ct = content_type.lower()
    if "image" in ct:
        return MessageType.IMAGE
    elif "audio" in ct or "ogg" in ct:
        return MessageType.AUDIO
    elif "video" in ct:
        return MessageType.VIDEO
    elif "pdf" in ct or "document" in ct or "text" in ct:
        return MessageType.DOCUMENT
    return MessageType.UNSUPPORTED


@router.post("/whatsapp", status_code=status.HTTP_200_OK)
async def receive_twilio_whatsapp_webhook(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Receive, validate, normalize and queue incoming Twilio WhatsApp messages."""
    form_data = await request.form()
    form_dict = {k: v for k, v in form_data.items()}

    # 1. Validate Twilio Request Signature
    if not validate_twilio_signature(request, form_dict):
        logger.warning("Rejected Twilio webhook with invalid signature")
        raise ForbiddenException("Invalid Twilio signature")

    parsed = parse_twilio_webhook_data(form_dict)
    if not parsed.message_sid or not parsed.clean_phone:
        logger.warning("Ignored malformed Twilio payload without MessageSid or From")
        return Response(content=TWIML_EMPTY_RESPONSE, media_type="application/xml")

    # 2. Check Idempotency via WebhookEvent
    webhook_repo = WebhookRepository(session)
    event_id = f"twilio_inbound_{parsed.message_sid}"
    event, is_new = await webhook_repo.record_event(
        event_id=event_id,
        event_type="TWILIO_WHATSAPP_INBOUND",
        payload=form_dict,
    )

    if not is_new:
        logger.info("Duplicate Twilio message '%s' received, returning empty TwiML", parsed.message_sid)
        return Response(content=TWIML_EMPTY_RESPONSE, media_type="application/xml")

    # 3. Create or Update Lead
    lead_repo = LeadRepository(session)
    source = LeadSource.META_AD if parsed.referral_source else LeadSource.ORGANIC_WHATSAPP
    lead, is_new_lead = await lead_repo.create_or_get_lead(
        phone=parsed.clean_phone,
        name=parsed.profile_name,
        source=source,
    )

    # 4. Find or Create Active Conversation
    conv_repo = ConversationRepository(session)
    conversation, is_new_conv = await conv_repo.get_or_create_by_lead_id(lead.id)
    now = utc_now()

    # Maintain rolling 24-hour Customer Service Window
    conversation.last_message_at = now
    conversation.last_customer_message_at = now
    conversation.customer_service_window_expires_at = now + timedelta(
        hours=settings.CUSTOMER_SERVICE_WINDOW_HOURS
    )
    lead.last_contact_at = now
    lead.last_customer_message_at = now

    # 5. Determine Message Type & Media Metadata
    msg_type = MessageType.TEXT
    media_meta = None
    if parsed.num_media > 0 and parsed.media_url:
        msg_type = _get_media_type_from_content_type(parsed.media_content_type)
        media_meta = {
            "media_url": parsed.media_url,
            "content_type": parsed.media_content_type,
            "num_media": parsed.num_media,
        }

    # 6. Persist Inbound Message
    msg_repo = MessageRepository(session)
    saved_msg = await msg_repo.create_message(
        conversation_id=conversation.id,
        direction=MessageDirection.INBOUND,
        sender_type=SenderType.CUSTOMER,
        message_type=msg_type,
        content=parsed.body or None,
        twilio_message_sid=parsed.message_sid,
        whatsapp_message_id=parsed.message_sid,
        media_metadata=media_meta,
        delivery_status=DeliveryStatus.DELIVERED,
        received_at=now,
    )

    # 7. AI Processing & Reply Generation
    # Detect sandbox opt-in keyword (e.g. "join twilio-trial")
    is_join_msg = bool(parsed.body and parsed.body.strip().lower().startswith("join "))
    if is_join_msg:
        logger.info("Sandbox join message detected: %s. Returning empty TwiML response.", parsed.body)
        await session.commit()
        return _build_twiml_response(TWIML_EMPTY_RESPONSE)

    # In Twilio Sandbox / Tryout mode, return TwiML directly to satisfy Twilio Tryout UI constraints
    if settings.TWILIO_USE_SANDBOX and conversation.mode == ConversationMode.AI_ACTIVE and parsed.body:
        from twilio.twiml.messaging_response import MessagingResponse

        from app.repositories.ai_run_repository import AIRunRepository
        from app.repositories.knowledge_repository import KnowledgeRepository
        from app.repositories.tag_repository import TagRepository
        from app.services.ai.client import GeminiAIClient
        from app.services.ai.context import ConversationContextService
        from app.services.qualification.qualification_service import QualificationOrchestrator

        context_service = ConversationContextService(session)
        qual_orchestrator = QualificationOrchestrator(session)
        know_repo = KnowledgeRepository(session)
        tag_repo = TagRepository(session)
        ai_run_repo = AIRunRepository(session)
        ai = GeminiAIClient()

        context = await context_service.build_context(lead, conversation.id)
        knowledge_entries = await know_repo.get_active_entries()
        active_tags = await tag_repo.list_active_tags()
        allowed_tag_names = [t.name for t in active_tags]

        analysis, metrics = await ai.generate_reply_and_analysis(
            context=context,
            latest_message=parsed.body,
            knowledge_entries=knowledge_entries,
            allowed_tags=allowed_tag_names,
        )

        await qual_orchestrator.process_ai_analysis(lead, analysis)

        await ai_run_repo.record_run(
            conversation_id=conversation.id,
            model=metrics["model"],
            input_token_count=metrics["input_tokens"],
            output_token_count=metrics["output_tokens"],
            latency=metrics["latency"],
            status=metrics["status"],
            error=metrics.get("error"),
        )

        if analysis.human_handoff_requested or analysis.callback_requested:
            conversation.mode = ConversationMode.HUMAN_ACTIVE
            await lead_repo.update_status(
                lead=lead,
                new_status=LeadStatus.HUMAN_HANDOFF,
                changed_by="AI_SYSTEM",
                reason="Customer requested callback or human agent assistance",
            )

        # Record outbound AI message in database
        await msg_repo.create_message(
            conversation_id=conversation.id,
            direction=MessageDirection.OUTBOUND,
            sender_type=SenderType.AI,
            message_type=MessageType.TEXT,
            content=analysis.reply,
            delivery_status=DeliveryStatus.SENT,
            sent_at=now,
        )

        await session.commit()

        # In Twilio Sandbox, deliver using the pre-approved Sandbox template SID
        from app.services.twilio.messaging import TwilioWhatsAppProvider
        provider = TwilioWhatsAppProvider()
        try:
            sid = await provider.send_template(
                to=lead.whatsapp_phone,
                template_id="HXfe5ab5f00277942d4d4200328b4d403c",
                variables={},
            )
            logger.info("Delivered template message to %s (SID: %s)", lead.whatsapp_phone, sid)
        except Exception as e:
            logger.error("Failed to send template to %s: %s", lead.whatsapp_phone, e)

        return _build_twiml_response(TWIML_EMPTY_RESPONSE)

    elif conversation.mode == ConversationMode.AI_ACTIVE:
        job_repo = JobRepository(session)
        job = await job_repo.enqueue(
            job_type="PROCESS_MESSAGE",
            payload={
                "conversation_id": str(conversation.id),
                "message_id": str(saved_msg.id),
                "lead_id": str(lead.id),
                "provider": "twilio",
            },
            conversation_id=conversation.id,
        )
        logger.info("Enqueued AI processing job id=%s for message id=%s", job.id, saved_msg.id)
        await session.commit()
        return _build_twiml_response(TWIML_EMPTY_RESPONSE)
    else:
        logger.info(
            "Conversation id=%s is in mode %s; skipping AI background job",
            conversation.id,
            conversation.mode,
        )
        await session.commit()
        return _build_twiml_response(TWIML_EMPTY_RESPONSE)


@router.post("/status", status_code=status.HTTP_200_OK)
async def receive_twilio_status_callback(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Handle Twilio message delivery status callbacks asynchronously."""
    form_data = await request.form()
    form_dict = {k: v for k, v in form_data.items()}

    # Validate signature if present
    if not validate_twilio_signature(request, form_dict):
        logger.warning("Rejected Twilio status callback with invalid signature")
        raise ForbiddenException("Invalid Twilio signature")

    message_sid = form_dict.get("MessageSid")
    raw_status = form_dict.get("MessageStatus", "").lower()
    error_code = form_dict.get("ErrorCode")
    error_message = form_dict.get("ErrorMessage")

    if not message_sid:
        return Response(content="", status_code=status.HTTP_200_OK, media_type="text/plain")

    # Map Twilio status to internal DeliveryStatus
    status_map = {
        "queued": DeliveryStatus.QUEUED,
        "accepted": DeliveryStatus.ACCEPTED,
        "sending": DeliveryStatus.SENDING,
        "sent": DeliveryStatus.SENT,
        "delivered": DeliveryStatus.DELIVERED,
        "read": DeliveryStatus.READ,
        "failed": DeliveryStatus.FAILED,
        "undelivered": DeliveryStatus.UNDELIVERED,
    }
    mapped_status = status_map.get(raw_status)

    if mapped_status:
        msg_repo = MessageRepository(session)
        await msg_repo.update_delivery_status(message_sid, mapped_status)

    # Update Outbound tracking record if exists
    outbound_repo = OutboundRepository(session)
    await outbound_repo.update_status(
        twilio_message_sid=message_sid,
        status=raw_status.upper(),
        error_code=str(error_code) if error_code else None,
        error_message=str(error_message) if error_message else None,
    )

    await session.commit()
    return JSONResponse(
        content={"status": "ok", "delivery_status": raw_status},
        status_code=status.HTTP_200_OK,
    )
