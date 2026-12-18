"""Background job execution handlers for WhatsApp messages and delivery statuses."""

import uuid
from typing import Any

from sqlalchemy import desc, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AIError
from app.core.logging import logger
from app.models.base import utc_now
from app.models.conversation import ConversationMode
from app.models.lead import Lead, LeadSource, LeadStatus, LeadStatusHistory
from app.services.automations import engine as automation_engine
from app.services.broadcasts import service as broadcast_service
from app.models.message import DeliveryStatus, Message, MessageDirection, MessageType, SenderType
from app.models.webhook_event import WebhookProcessingStatus
from app.repositories.ai_run_repository import AIRunRepository
from app.repositories.campaign_repository import CampaignRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.lead_repository import LeadRepository
from app.services.messaging.opt_out import (
    META_ERROR_USER_STOPPED_MARKETING,
    OptOutSource,
    handle_inbound_keyword,
    mark_opted_out,
)
from app.repositories.message_repository import MessageRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.tag_repository import TagRepository
from app.repositories.webhook_repository import WebhookRepository
from app.services.ai.client import GeminiAIClient
from app.services.ai.context import ConversationContextService
from app.services.qualification.qualification_service import QualificationOrchestrator
from app.services.whatsapp.client import WhatsAppClient
from app.services.whatsapp.policy import MessagingPolicyService
from app.services.whatsapp.webhook_parser import WhatsAppWebhookParser


async def _acquire_sender_lock(session: AsyncSession, org_id: uuid.UUID, sender_key: str) -> None:
    """Serialize concurrent jobs for the same (org, sender) on PostgreSQL."""
    bind = session.bind
    if bind and bind.dialect.name == "postgresql":
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": f"{org_id}:{sender_key}"},
        )


def _is_final_attempt(payload: dict[str, Any]) -> bool:
    """True on the job's last retry (the worker injects _attempt / _max_attempts)."""
    attempt = payload.get("_attempt")
    max_attempts = payload.get("_max_attempts")
    return attempt is not None and max_attempts is not None and attempt >= max_attempts


async def _has_outbound_reply(session: AsyncSession, inbound_message_id: str) -> bool:
    """Whether we already sent a reply (AI or system) to this inbound message.

    Inbound messages are committed as soon as they arrive so leads show up instantly;
    a retried job uses this to resume at the reply step instead of skipping, and to
    never reply twice.
    """
    row = await session.execute(
        select(Message.id)
        .where(
            Message.reply_to_message_id == inbound_message_id,
            Message.direction == MessageDirection.OUTBOUND,
        )
        .limit(1)
    )
    return row.first() is not None


async def _conversation_has_outbound(session: AsyncSession, conversation_id: uuid.UUID) -> bool:
    """Whether the business has ever replied in this conversation."""
    row = await session.execute(
        select(Message.id)
        .where(
            Message.conversation_id == conversation_id,
            Message.direction == MessageDirection.OUTBOUND,
        )
        .limit(1)
    )
    return row.first() is not None


async def _emit_inbound_lead_notifications(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    lead: Lead,
    conv: Any,
    is_new_lead: bool,
    preview_text: str | None,
    channel_label: str,
) -> None:
    """Emit LEAD_CREATED and/or INBOUND_MESSAGE (during handoff) safely."""
    try:
        from app.models.notification import NotificationPriority, NotificationType
        from app.services.notifications import NotificationService

        lead_label = lead.name or lead.whatsapp_phone or lead.instagram_username or "New Lead"
        recipients = [lead.assigned_agent_id] if lead.assigned_agent_id else None

        if is_new_lead:
            async with session.begin_nested():
                await NotificationService.emit(
                    session,
                    organization_id=org_id,
                    type=NotificationType.LEAD_CREATED,
                    priority=NotificationPriority.NORMAL,
                    title=f"New {channel_label} Lead",
                    body=f"{lead_label} started a conversation on {channel_label}.",
                    recipient_user_ids=recipients,
                    entity_type="lead",
                    entity_id=str(lead.id),
                    action_url=f"/dashboard/inbox?leadId={lead.id}",
                    dedup_key=f"lead-created-{lead.id}",
                    dedup_window_seconds=300,
                    metadata={"channel": channel_label, "lead_id": str(lead.id)},
                )

        if lead.current_status == LeadStatus.HUMAN_HANDOFF or conv.mode == ConversationMode.HUMAN_ACTIVE:
            snippet = (preview_text or "Sent a message").strip()[:120]
            async with session.begin_nested():
                await NotificationService.emit(
                    session,
                    organization_id=org_id,
                    type=NotificationType.INBOUND_MESSAGE,
                    priority=NotificationPriority.HIGH,
                    title=f"New Message from {lead_label}",
                    body=snippet,
                    recipient_user_ids=recipients,
                    entity_type="conversation",
                    entity_id=str(conv.id),
                    action_url=f"/dashboard/inbox?leadId={lead.id}",
                    dedup_key=f"inbound-{lead.id}",
                    dedup_window_seconds=30,
                    metadata={"channel": channel_label, "lead_id": str(lead.id)},
                )
    except Exception as exc:
        logger.warning("Inbound notification hook failed for lead %s: %s", lead.id, exc)


async def handle_whatsapp_message_job(
    session: AsyncSession,
    payload: dict[str, Any],
    ai_client: GeminiAIClient | None = None,
    whatsapp_client: WhatsAppClient | None = None,
) -> None:
    """End-to-end pipeline processing incoming WhatsApp messages."""
    raw_payload = payload.get("payload", {})
    event_id = payload.get("event_id")

    parsed = WhatsAppWebhookParser.parse_payload(raw_payload)
    messages = parsed["messages"]
    if not messages:
        logger.info("No actionable messages found in payload %s", event_id)
        return

    lead_repo = LeadRepository(session)
    conv_repo = ConversationRepository(session)
    msg_repo = MessageRepository(session)
    camp_repo = CampaignRepository(session)
    know_repo = KnowledgeRepository(session)
    tag_repo = TagRepository(session)
    ai_run_repo = AIRunRepository(session)
    context_service = ConversationContextService(session)
    qual_orchestrator = QualificationOrchestrator(session)

    # Resolve organization from Meta phone_number_id in webhook metadata
    org_repo = OrganizationRepository(session)
    phone_number_id: str | None = None
    for entry in raw_payload.get("entry", []):
        for change in entry.get("changes", []):
            pn_id = change.get("value", {}).get("metadata", {}).get("phone_number_id")
            if pn_id:
                phone_number_id = str(pn_id)
                break
        if phone_number_id:
            break

    channel = (
        await org_repo.get_channel_by_phone_number_id(phone_number_id)
        if phone_number_id
        else None
    )
    resolved_org_id = (
        channel.organization_id
        if channel
        else uuid.UUID("00000000-0000-0000-0000-000000000001")
    )
    ai = ai_client or await GeminiAIClient.for_organization(resolved_org_id, session)

    if whatsapp_client is not None:
        wa = whatsapp_client
    elif channel and channel.phone_number_id and channel.access_token:
        wa = WhatsAppClient(access_token=channel.access_token, phone_number_id=channel.phone_number_id)
    else:
        wa = await WhatsAppClient.for_organization(resolved_org_id, session)

    for msg in messages:
        # 1. Serialize same-sender bursts on PostgreSQL, then lookup/create Lead
        await _acquire_sender_lock(session, resolved_org_id, f"wa:{msg.from_phone}")
        source = LeadSource.META_AD if msg.referral else LeadSource.ORGANIC_WHATSAPP
        lead, is_new_lead = await lead_repo.create_or_get_lead(
            phone=msg.from_phone,
            name=msg.sender_name,
            source=source,
            organization_id=resolved_org_id,
        )

        # 2. Conversation lookup or creation
        conv, _ = await conv_repo.get_or_create_by_lead_id(lead.id)
        if conv.organization_id is None or channel is not None:
            conv.organization_id = resolved_org_id

        # 3. Duplicate / retry check (by wamid)
        existing_msg = await msg_repo.get_by_whatsapp_id(msg.message_id)
        if existing_msg:
            if msg.is_echo or existing_msg.sender_type != SenderType.CUSTOMER:
                continue
            if await _has_outbound_reply(session, msg.message_id):
                logger.info("Message %s already answered. Skipping duplicate.", msg.message_id)
                continue
            # Saved on an earlier attempt, but the reply failed (e.g. Gemini outage):
            # resume at the reply step without re-recording the message.
            logger.info("Message %s saved but unanswered; resuming AI reply.", msg.message_id)
        else:
            # 4. Attribution capture if referral present
            if msg.referral:
                await camp_repo.create_attribution(
                    lead_id=lead.id,
                    conversation_id=conv.id,
                    referral_data=msg.referral,
                )

            # 5. Calculate Customer Service Window
            is_ctwa = bool(msg.referral)
            window_expiry = MessagingPolicyService.calculate_window_expiry(
                message_time=msg.timestamp,
                is_click_to_whatsapp=is_ctwa,
            )
            conv.customer_service_window_expires_at = window_expiry
            conv.last_customer_message_at = msg.timestamp
            conv.last_message_at = msg.timestamp
            lead.last_customer_message_at = msg.timestamp
            lead.last_contact_at = msg.timestamp

            # 6. Persist Incoming Message
            sender_type = SenderType.BUSINESS_APP if msg.is_echo else SenderType.CUSTOMER
            await msg_repo.create_message(
                conversation_id=conv.id,
                direction=MessageDirection.INBOUND,
                sender_type=sender_type,
                message_type=msg.message_type,
                content=msg.content,
                whatsapp_message_id=msg.message_id,
                media_metadata=msg.media_metadata,
                delivery_status=DeliveryStatus.DELIVERED,
                reply_to_message_id=msg.reply_to_message_id,
                received_at=msg.timestamp,
                organization_id=resolved_org_id,
            )
            if not msg.is_echo:
                await _on_customer_message(session, lead)
                await _emit_inbound_lead_notifications(
                    session,
                    org_id=resolved_org_id,
                    lead=lead,
                    conv=conv,
                    is_new_lead=is_new_lead,
                    preview_text=msg.content,
                    channel_label="WhatsApp",
                )

            # Commit now so the lead and message show up in the dashboard immediately,
            # before the (possibly slow or retried) AI reply below.
            await session.commit()

        # 6. Coexistence check: If message is an echo from the WhatsApp Business App
        if msg.is_echo:
            logger.info("Echo message detected from mobile Business App. Shifting to HUMAN_ACTIVE.")
            conv.mode = ConversationMode.HUMAN_ACTIVE
            await lead_repo.update_status(
                lead=lead,
                new_status=LeadStatus.HUMAN_HANDOFF,
                changed_by="BUSINESS_APP",
                reason="Detected agent reply from mobile WhatsApp Business App",
            )
            await session.commit()
            continue

        # 6b. Marketing opt-out / opt-in keywords (STOP, START...): confirm and skip the AI.
        keyword_reply = await handle_inbound_keyword(session, lead, msg.content, resolved_org_id)
        if keyword_reply:
            if lead.marketing_opt_out_at:
                await automation_engine.on_opt_out(session, lead)
            res = await wa.send_text_message(to_phone=lead.whatsapp_phone, body=keyword_reply)
            await msg_repo.create_message(
                conversation_id=conv.id,
                direction=MessageDirection.OUTBOUND,
                sender_type=SenderType.SYSTEM,
                message_type=MessageType.TEXT,
                content=keyword_reply,
                whatsapp_message_id=(res.get("messages") or [{}])[0].get("id"),
                delivery_status=DeliveryStatus.SENT,
                reply_to_message_id=msg.message_id,
                sent_at=utc_now(),
                organization_id=resolved_org_id,
            )
            conv.last_message_at = utc_now()
            await session.commit()
            continue

        # 7. Check Conversation Mode: Stop if HUMAN_ACTIVE or AI_PAUSED
        if conv.mode in [ConversationMode.HUMAN_ACTIVE, ConversationMode.AI_PAUSED]:
            logger.info(
                "Conversation %s is in %s mode. Suppressing automated AI reply.",
                conv.id,
                conv.mode.value,
            )
            await session.commit()
            continue

        # Check global AI enabled setting
        if not settings.AI_ENABLED:
            logger.info("AI is globally disabled in configuration. Suppressing reply.")
            await session.commit()
            continue

        # 7b. Post-handoff grace window: allow up to 4 AI replies after HUMAN_HANDOFF,
        # then send the handoff message and switch conversation to HUMAN_ACTIVE.
        if lead.current_status == LeadStatus.HUMAN_HANDOFF:
            handoff_at = (
                await session.execute(
                    select(LeadStatusHistory.created_at)
                    .where(
                        LeadStatusHistory.lead_id == lead.id,
                        LeadStatusHistory.new_status == LeadStatus.HUMAN_HANDOFF.value,
                    )
                    .order_by(desc(LeadStatusHistory.created_at))
                    .limit(1)
                )
            ).scalar_one_or_none()

            if handoff_at is not None:
                post_handoff_ai_count = (
                    await session.execute(
                        select(func.count(Message.id)).where(
                            Message.conversation_id == conv.id,
                            Message.direction == MessageDirection.OUTBOUND,
                            Message.sender_type == SenderType.AI,
                            Message.created_at > handoff_at,
                        )
                    )
                ).scalar() or 0

                if post_handoff_ai_count >= 4:
                    conv.mode = ConversationMode.HUMAN_ACTIVE
                    handoff_reply = "Our team member has all your details and will connect with you shortly."
                    try:
                        from app.services.playbook.service import PlaybookService

                        pb_v = await PlaybookService(session).get_active_playbook_version(resolved_org_id)
                        if pb_v and isinstance(pb_v.handoff_config, dict) and pb_v.handoff_config.get("handoff_message"):
                            handoff_reply = str(pb_v.handoff_config["handoff_message"])
                    except Exception:
                        pass

                    outbound_res = await wa.send_text_message(
                        to_phone=lead.whatsapp_phone,
                        body=handoff_reply,
                        reply_to_message_id=msg.message_id,
                    )
                    outbound_wamid = (outbound_res.get("messages") or [{}])[0].get("id")
                    conv.last_message_at = utc_now()
                    lead.last_agent_message_at = conv.last_message_at  # marks the lead as answered
                    await msg_repo.create_message(
                        conversation_id=conv.id,
                        direction=MessageDirection.OUTBOUND,
                        sender_type=SenderType.SYSTEM,
                        message_type=MessageType.TEXT,
                        content=handoff_reply,
                        whatsapp_message_id=outbound_wamid,
                        delivery_status=DeliveryStatus.SENT,
                        reply_to_message_id=msg.message_id,
                        sent_at=utc_now(),
                    )
                    await session.commit()
                    logger.info(
                        "Post-handoff 4-reply limit reached for conversation %s; sent final handoff notice and switched to HUMAN_ACTIVE.",
                        conv.id,
                    )
                    continue

        # 8. Per-org daily AI cap check (only applies when using platform Gemini key)
        if settings.AI_DAILY_ORG_REPLY_CAP > 0 and ai.api_key == settings.GEMINI_API_KEY:
            day_start = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
            used_today = await ai_run_repo.count_org_runs_since(resolved_org_id, day_start)
            if used_today >= settings.AI_DAILY_ORG_REPLY_CAP:
                logger.warning(
                    "Org %s reached daily AI reply cap (%s/%s). Saving message for human.",
                    resolved_org_id,
                    used_today,
                    settings.AI_DAILY_ORG_REPLY_CAP,
                )
                await session.commit()
                continue

        # 9. AI Conversation Engine Execution
        active_tags = await tag_repo.list_active_tags()
        allowed_tag_names = [t.name for t in active_tags]

        analysis = None
        metrics = None

        if getattr(settings, "AI_CONTEXT_ENGINE", "v1") == "v2":
            try:
                from app.services.ai.context_builder import RuntimeContextBuilder
                from app.services.playbook.service import PlaybookService

                pb_service = PlaybookService(session)
                target_org_id = resolved_org_id
                playbook_version = await pb_service.get_active_playbook_version(target_org_id)

                if playbook_version:
                    context_builder = RuntimeContextBuilder(session)
                    runtime_context = await context_builder.build_runtime_context(
                        lead=lead,
                        conversation_id=conv.id,
                        latest_message=msg.content or "",
                    )
                    analysis, metrics = await ai.generate_with_playbook(
                        runtime_context=runtime_context,
                        playbook_version=playbook_version,
                        allowed_tags=allowed_tag_names,
                    )
                    logger.info("Executed v2 Business Playbook Context Engine (version %s)", playbook_version.version_number)
            except AIError:
                # Gemini itself failed: v1 would hit the same outage and reply without the
                # playbook, so let the outer handler retry or park the message instead.
                if not _is_final_attempt(payload):
                    raise
                logger.error(
                    "Gemini unavailable on final attempt; saving WhatsApp message %s for a human without an AI reply.",
                    msg.message_id,
                )
                await session.commit()
                continue
            except Exception as exc:
                logger.error("v2 Context Engine failed: %s. Falling back to v1.", exc)
                analysis = None

        if not analysis:
            context = await context_service.build_context(lead, conv.id)
            knowledge_entries = await know_repo.get_active_entries(resolved_org_id)
            try:
                analysis, metrics = await ai.generate_reply_and_analysis(
                    context=context,
                    latest_message=msg.content or "",
                    knowledge_entries=knowledge_entries,
                    allowed_tags=allowed_tag_names,
                )
            except AIError:
                if not _is_final_attempt(payload):
                    raise  # worker rolls back and retries with backoff
                logger.error(
                    "Gemini unavailable on final attempt; saving WhatsApp message %s for a human without an AI reply.",
                    msg.message_id,
                )
                await session.commit()
                continue

        # 9. CRITICAL RACE CONDITION GUARD:
        # Re-check conversation mode in fresh state right before sending outbound message
        await session.refresh(conv)
        if conv.mode in [ConversationMode.HUMAN_ACTIVE, ConversationMode.AI_PAUSED]:
            logger.warning(
                "Race condition avoided: Conversation %s mode shifted to %s during AI run. Discarding reply.",
                conv.id,
                conv.mode.value,
            )
            await session.commit()
            continue

        # Keep conv.mode = AI_ACTIVE for the 4-question post-handoff grace window
        # (LeadStatusMachine still marks lead.current_status = HUMAN_HANDOFF;
        # human replies or >4 follow-ups switch conv.mode to HUMAN_ACTIVE).

        # 9b. AI-Assisted Google Meet Auto-Scheduling (when org has Google Calendar connected)
        if getattr(analysis, "meeting_requested", False) and getattr(analysis, "meeting_datetime_iso", None):
            try:
                from datetime import datetime
                from zoneinfo import ZoneInfo
                from app.services.integrations.google_meet import (
                    CalendarAuthExpiredError,
                    GoogleMeetService,
                    SlotConflictError,
                )

                conn = await GoogleMeetService.get_connection(resolved_org_id, session)
                if conn:
                    if conn.needs_reconnect:
                        raise CalendarAuthExpiredError(
                            conn.last_error or "Google Calendar authorization expired."
                        )
                    parsed_dt = datetime.fromisoformat(analysis.meeting_datetime_iso)
                    try:
                        meeting = await GoogleMeetService.schedule_meet_for_lead(
                            organization_id=resolved_org_id,
                            lead_id=lead.id,
                            title=analysis.meeting_topic or f"Discovery Call - {lead.name or lead.whatsapp_phone}",
                            start_time=parsed_dt,
                            duration_minutes=30,
                            timezone=settings.DEFAULT_TIMEZONE,
                            session=session,
                            description=analysis.conversation_summary,
                            attendee_email=analysis.attendee_email,
                            booked_by="AI",
                        )
                        if meeting.meet_link:
                            local_dt = meeting.start_time.astimezone(ZoneInfo(meeting.timezone))
                            when_str = local_dt.strftime("%d %b %Y at %I:%M %p")
                            analysis.reply = (
                                f"{analysis.reply.rstrip()}\n\n"
                                f"Meeting Confirmed: {when_str} ({meeting.timezone})\n"
                                f"Google Meet: {meeting.meet_link}"
                            )
                    except SlotConflictError as conflict_exc:
                        tz = ZoneInfo(settings.DEFAULT_TIMEZONE)
                        req_str = parsed_dt.astimezone(tz).strftime("%d %b at %I:%M %p")
                        if conflict_exc.suggested_slots:
                            opts = " or ".join(
                                s.astimezone(tz).strftime("%d %b at %I:%M %p")
                                for s in conflict_exc.suggested_slots
                            )
                            analysis.reply = (
                                f"Our {req_str} slot is already booked with another client. "
                                f"Would {opts} ({settings.DEFAULT_TIMEZONE}) work for you instead?"
                            )
                        else:
                            analysis.reply = (
                                f"Our {req_str} slot is already booked. "
                                f"Could you share another preferred day and time?"
                            )
            except CalendarAuthExpiredError as auth_exc:
                logger.warning(
                    "Google Calendar needs reconnect for org %s; switching lead %s to HUMAN_HANDOFF (%s)",
                    resolved_org_id,
                    lead.id,
                    auth_exc,
                )
                analysis.reply = (
                    "I've noted your preferred time team will share the meeting invite with you shortly."
                )
                analysis.human_handoff_requested = True
            except Exception as meet_exc:
                logger.warning("AI auto-schedule Google Meet skipped for lead %s: %s", lead.id, meet_exc)

        # 10. Dispatch Outbound Message via WhatsApp Cloud API immediately for minimum user-perceived latency
        outbound_res = await wa.send_text_message(
            to_phone=lead.whatsapp_phone,
            body=analysis.reply,
            reply_to_message_id=msg.message_id,
        )

        outbound_wamid = None
        if outbound_res.get("messages"):
            outbound_wamid = outbound_res["messages"][0].get("id")

        # 11. Qualification, Scoring, Tagging & AI Telemetry (after reply is already on its way)
        await qual_orchestrator.process_ai_analysis(lead, analysis)

        await ai_run_repo.record_run(
            conversation_id=conv.id,
            model=metrics["model"],
            input_token_count=metrics["input_tokens"],
            output_token_count=metrics["output_tokens"],
            latency=metrics["latency"],
            status=metrics["status"],
            error=metrics.get("error"),
        )

        # 13. Persist Outbound Message
        conv.last_message_at = utc_now()
        lead.last_agent_message_at = conv.last_message_at  # marks the lead as answered
        await msg_repo.create_message(
            conversation_id=conv.id,
            direction=MessageDirection.OUTBOUND,
            sender_type=SenderType.AI,
            message_type=MessageType.TEXT,
            content=analysis.reply,
            whatsapp_message_id=outbound_wamid,
            delivery_status=DeliveryStatus.SENT,
            reply_to_message_id=msg.message_id,
            sent_at=utc_now(),
            organization_id=resolved_org_id,
        )

        # 14. Mark incoming message as read
        await wa.mark_message_as_read(msg.message_id)

    # Mark webhook event completed
    if event_id:
        webhook_repo = WebhookRepository(session)
        await webhook_repo.mark_processed(event_id, WebhookProcessingStatus.COMPLETED)

    await session.commit()
    logger.info("Successfully processed WhatsApp message job for event %s", event_id)


def _meta_error_codes(error_details: dict[str, Any]) -> list[str]:
    return [str(e.get("code")) for e in (error_details.get("errors") or []) if e.get("code") is not None]


async def _on_customer_message(session: AsyncSession, lead: Lead) -> None:
    """Campaign reply attribution + follow-up exit rules. Never blocks the inbound pipeline."""
    try:
        async with session.begin_nested():
            await broadcast_service.on_inbound_reply(session, lead.id)
            await automation_engine.on_inbound_message(session, lead)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Phase 3 inbound hooks failed for lead %s: %s", lead.id, exc)


async def _record_send_failure(session: AsyncSession, message: Message, error_details: dict[str, Any]) -> None:
    """Keep Meta's error on the message and opt out leads who stopped marketing messages."""
    message.media_metadata = {**(message.media_metadata or {}), "send_error": error_details}
    if META_ERROR_USER_STOPPED_MARKETING in _meta_error_codes(error_details):
        conv = await ConversationRepository(session).get_by_id(message.conversation_id)
        lead = await LeadRepository(session).get_by_id(conv.lead_id) if conv else None
        if lead is not None:
            mark_opted_out(lead, OptOutSource.META_BLOCKED)


async def handle_whatsapp_status_job(
    session: AsyncSession,
    payload: dict[str, Any],
) -> None:
    """Process incoming WhatsApp message delivery receipts (sent, delivered, read, failed)."""
    raw_payload = payload.get("payload", {})
    event_id = payload.get("event_id")

    parsed = WhatsAppWebhookParser.parse_payload(raw_payload)
    statuses = parsed["statuses"]
    if not statuses:
        return

    msg_repo = MessageRepository(session)
    for st in statuses:
        updated = await msg_repo.update_delivery_status(
            whatsapp_message_id=st.status_id,
            status=st.status,
        )
        logger.info("Updated delivery status for %s to %s", st.status_id, st.status.value)
        if updated is not None and st.status == DeliveryStatus.FAILED and st.error_details:
            await _record_send_failure(session, updated, st.error_details)
        if updated is not None and updated.origin_type == "BROADCAST":
            await broadcast_service.on_delivery_status(
                session, st.status_id, st.status.value, _meta_error_codes(st.error_details or {})
            )

    if event_id:
        webhook_repo = WebhookRepository(session)
        await webhook_repo.mark_processed(event_id, WebhookProcessingStatus.COMPLETED)

    await session.commit()


async def handle_instagram_message_job(
    session: AsyncSession,
    payload: dict[str, Any],
    ai_client: GeminiAIClient | None = None,
) -> None:
    """Process incoming Instagram DM / Message Request and reply with the org's AI Playbook."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from app.models.organization import InstagramChannel
    from app.services.instagram.client import InstagramClient

    event_id = payload.get("webhook_event_id")
    ig_account_id = str(payload.get("instagram_account_id") or "").strip()
    messaging_event = payload.get("messaging_event") or {}
    msg_obj = messaging_event.get("message") or {}

    mid = str(msg_obj.get("mid") or "").strip()
    sender_id = str((messaging_event.get("sender") or {}).get("id") or "").strip()
    text_body = (msg_obj.get("text") or "").strip()

    if not mid or not sender_id:
        return

    # 1. Resolve active Instagram channel & organization
    channel = (
        await session.execute(
            select(InstagramChannel).where(
                InstagramChannel.instagram_account_id == ig_account_id,
                InstagramChannel.status == "ACTIVE",
            )
        )
    ).scalar_one_or_none()
    if not channel or not channel.access_token:
        logger.warning("No active InstagramChannel for account %s; skipping.", ig_account_id)
        return

    resolved_org_id = channel.organization_id
    ig_client = InstagramClient(
        access_token=channel.access_token,
        instagram_account_id=channel.instagram_account_id,
    )

    lead_repo = LeadRepository(session)
    conv_repo = ConversationRepository(session)
    msg_repo = MessageRepository(session)
    tag_repo = TagRepository(session)
    ai_run_repo = AIRunRepository(session)
    context_service = ConversationContextService(session)
    know_repo = KnowledgeRepository(session)
    qual_orchestrator = QualificationOrchestrator(session)
    ai = ai_client or await GeminiAIClient.for_organization(resolved_org_id, session)

    # 2. Serialize same-sender bursts on PostgreSQL, fetch profile, and upsert Lead
    await _acquire_sender_lock(session, resolved_org_id, f"ig:{sender_id}")
    existing_lead = await lead_repo.get_by_instagram_user_id(sender_id, resolved_org_id)
    ig_username = existing_lead.instagram_username if existing_lead else None
    ig_name = existing_lead.name if existing_lead else None
    if not existing_lead or not ig_username:
        profile = await ig_client.get_user_profile(sender_id)
        ig_username = profile.get("username") or ig_username
        ig_name = profile.get("name") or ig_name

    lead, is_new_lead = await lead_repo.create_or_get_instagram_lead(
        instagram_user_id=sender_id,
        username=ig_username,
        name=ig_name,
        organization_id=resolved_org_id,
    )

    conv, is_new_conv = await conv_repo.get_or_create_by_lead_id(lead.id, channel="INSTAGRAM")
    conv.channel = "INSTAGRAM"
    if conv.organization_id is None:
        conv.organization_id = resolved_org_id

    attachments = msg_obj.get("attachments") or []
    content_text = text_body or ("[Instagram Media Attachment]" if attachments else "[Unsupported message]")

    # 3. Duplicate / retry check, then persist inbound message
    existing_msg = await msg_repo.get_by_whatsapp_id(mid)
    if existing_msg:
        if await _has_outbound_reply(session, mid):
            logger.info("Instagram message %s already answered. Skipping duplicate.", mid)
            return
        # Saved on an earlier attempt, but the reply failed: resume at the reply step.
        logger.info("Instagram message %s saved but unanswered; resuming AI reply.", mid)
    else:
        now_ts = utc_now()
        conv.customer_service_window_expires_at = now_ts + timedelta(hours=24)
        conv.last_customer_message_at = now_ts
        conv.last_message_at = now_ts
        lead.last_customer_message_at = now_ts
        lead.last_contact_at = now_ts

        await msg_repo.create_message(
            conversation_id=conv.id,
            direction=MessageDirection.INBOUND,
            sender_type=SenderType.CUSTOMER,
            message_type=MessageType.TEXT if text_body else MessageType.IMAGE,
            content=content_text,
            whatsapp_message_id=mid,
            media_metadata={"attachments": attachments} if attachments else None,
            delivery_status=DeliveryStatus.DELIVERED,
            received_at=now_ts,
            organization_id=resolved_org_id,
        )
        await _on_customer_message(session, lead)
        await _emit_inbound_lead_notifications(
            session,
            org_id=resolved_org_id,
            lead=lead,
            conv=conv,
            is_new_lead=is_new_lead,
            preview_text=content_text,
            channel_label="Instagram",
        )

    # "Message Request" = the business has never replied in this thread. Checked from
    # stored messages, so it stays correct when a retried job resumes here.
    is_message_request = is_new_conv or not await _conversation_has_outbound(session, conv.id)

    # Commit now so the lead and message show up in the dashboard immediately,
    # before the (possibly slow or retried) AI reply below.
    await session.commit()

    # 4. Guard checks (mode, global AI, auto_reply_requests)
    if conv.mode in [ConversationMode.HUMAN_ACTIVE, ConversationMode.AI_PAUSED]:
        await session.commit()
        return
    if not settings.AI_ENABLED:
        await session.commit()
        return
    if is_message_request and not channel.auto_reply_requests:
        logger.info("Instagram auto_reply_requests disabled for org %s; saved without auto-reply.", resolved_org_id)
        await session.commit()
        return

    # 5. Execute v2 Business Playbook Context Engine (or v1 fallback)
    active_tags = await tag_repo.list_active_tags()
    allowed_tag_names = [t.name for t in active_tags]
    analysis = None
    metrics: dict[str, Any] = {}

    if settings.AI_CONTEXT_ENGINE == "v2":
        try:
            from app.services.ai.context_builder import RuntimeContextBuilder
            from app.services.playbook.service import PlaybookService

            pb_service = PlaybookService(session)
            playbook_version = await pb_service.get_active_playbook_version(resolved_org_id)
            if playbook_version:
                context_builder = RuntimeContextBuilder(session)
                runtime_context = await context_builder.build_runtime_context(
                    lead=lead,
                    conversation_id=conv.id,
                    latest_message=content_text,
                )
                analysis, metrics = await ai.generate_with_playbook(
                    runtime_context=runtime_context,
                    playbook_version=playbook_version,
                    allowed_tags=allowed_tag_names,
                )
        except AIError:
            # Gemini itself failed: retry the job (or park the message on the last try)
            # instead of answering without the playbook.
            if not _is_final_attempt(payload):
                raise
            logger.error(
                "Gemini unavailable on final attempt; saving Instagram message %s for a human without an AI reply.",
                mid,
            )
            await session.commit()
            return
        except Exception as exc:
            logger.error("Instagram v2 Context Engine failed: %s. Falling back to v1.", exc)
            analysis = None

    if not analysis:
        context = await context_service.build_context(lead, conv.id)
        knowledge_entries = await know_repo.get_active_entries(resolved_org_id)
        try:
            analysis, metrics = await ai.generate_reply_and_analysis(
                context=context,
                latest_message=content_text,
                knowledge_entries=knowledge_entries,
                allowed_tags=allowed_tag_names,
            )
        except AIError:
            if not _is_final_attempt(payload):
                raise  # worker rolls back and retries with backoff
            logger.error(
                "Gemini unavailable on final attempt; saving Instagram message %s for a human without an AI reply.",
                mid,
            )
            await session.commit()
            return

    await session.refresh(conv)
    if conv.mode in [ConversationMode.HUMAN_ACTIVE, ConversationMode.AI_PAUSED]:
        await session.commit()
        return

    # 6. Google Meet auto-scheduling if requested
    if getattr(analysis, "meeting_requested", False) and getattr(analysis, "meeting_datetime_iso", None):
        try:
            from app.services.integrations.google_meet import GoogleMeetService, SlotConflictError

            conn = await GoogleMeetService.get_connection(resolved_org_id, session)
            if conn:
                parsed_dt = datetime.fromisoformat(analysis.meeting_datetime_iso)
                try:
                    meeting = await GoogleMeetService.schedule_meet_for_lead(
                        organization_id=resolved_org_id,
                        lead_id=lead.id,
                        title=analysis.meeting_topic or f"Discovery Call - {lead.name or lead.instagram_username or sender_id}",
                        start_time=parsed_dt,
                        duration_minutes=30,
                        timezone=settings.DEFAULT_TIMEZONE,
                        session=session,
                        description=analysis.conversation_summary,
                        attendee_email=analysis.attendee_email,
                        booked_by="AI",
                    )
                    if meeting.meet_link:
                        local_dt = meeting.start_time.astimezone(ZoneInfo(meeting.timezone))
                        when_str = local_dt.strftime("%d %b %Y at %I:%M %p")
                        analysis.reply = (
                            f"{analysis.reply.rstrip()}\n\n"
                            f"Meeting Confirmed: {when_str} ({meeting.timezone})\n"
                            f"Google Meet: {meeting.meet_link}"
                        )
                except SlotConflictError as conflict_exc:
                    tz = ZoneInfo(settings.DEFAULT_TIMEZONE)
                    req_str = parsed_dt.astimezone(tz).strftime("%d %b at %I:%M %p")
                    if conflict_exc.suggested_slots:
                        opts = " or ".join(
                            s.astimezone(tz).strftime("%d %b at %I:%M %p")
                            for s in conflict_exc.suggested_slots
                        )
                        analysis.reply = (
                            f"Our {req_str} slot is already booked. "
                            f"Would {opts} ({settings.DEFAULT_TIMEZONE}) work instead?"
                        )
        except Exception as meet_exc:
            logger.warning("Instagram AI Google Meet auto-schedule skipped: %s", meet_exc)

    # 7. Dispatch reply via Instagram Messaging API (accepts Message Request automatically)
    outbound_res = await ig_client.send_text_message(
        recipient_igsid=sender_id,
        body=analysis.reply,
    )
    outbound_mid = outbound_res.get("message_id")

    await qual_orchestrator.process_ai_analysis(lead, analysis)
    await ai_run_repo.record_run(
        conversation_id=conv.id,
        model=metrics.get("model", settings.GEMINI_MODEL),
        input_token_count=metrics.get("input_tokens", 0),
        output_token_count=metrics.get("output_tokens", 0),
        latency=metrics.get("latency", 0.0),
        status=metrics.get("status", "SUCCESS"),
        error=metrics.get("error"),
    )

    conv.last_message_at = utc_now()
    lead.last_agent_message_at = conv.last_message_at  # marks the lead as answered
    await msg_repo.create_message(
        conversation_id=conv.id,
        direction=MessageDirection.OUTBOUND,
        sender_type=SenderType.AI,
        message_type=MessageType.TEXT,
        content=analysis.reply,
        whatsapp_message_id=outbound_mid,
        delivery_status=DeliveryStatus.SENT,
        reply_to_message_id=mid,
        sent_at=utc_now(),
        organization_id=resolved_org_id,
    )

    # webhook_events rows are keyed by event_id = the "ig_msg_<mid>" event key,
    # not by the row UUID in webhook_event_id.
    event_key = payload.get("event_key")
    if event_key:
        webhook_repo = WebhookRepository(session)
        await webhook_repo.mark_processed(event_key, WebhookProcessingStatus.COMPLETED)

    await session.commit()
    logger.info("Successfully processed Instagram message job for event %s", event_key or event_id)

