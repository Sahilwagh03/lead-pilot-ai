"""Broadcast lifecycle: recipient snapshot, throttled dispatch, delivery/reply tracking."""

import asyncio
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.jobs.types import JobType
from app.models.base import utc_now
from app.models.conversation import ConversationMode
from app.models.lead import Lead
from app.models.message import Message
from app.models.phase3 import BroadcastCampaign, BroadcastRecipient, CampaignStatus, RecipientStatus
from app.repositories.job_repository import JobRepository
from app.services.broadcasts.audience import apply_filter
from app.services.messaging.quiet_hours import local_day_start, next_allowed_time
from app.services.messaging.sender import (
    FREQUENCY_CAP_CODES,
    UNDELIVERABLE_CODES,
    business_name,
    get_conversation,
    over_frequency_cap,
    send_template,
)
from app.services.messaging.settings_service import get_messaging_settings
from app.services.messaging.opt_out import OptOutSource, mark_opted_out, META_ERROR_USER_STOPPED_MARKETING
from app.services.messaging.template_renderer import RenderContext
from app.services.whatsapp.client import WhatsAppClient

AUTO_PAUSE_MIN_ATTEMPTS = 40
AUTO_PAUSE_FAILURE_RATIO = 0.3


async def materialize_recipients(session: AsyncSession, campaign: BroadcastCampaign) -> int:
    """Snapshot the audience into broadcast_recipients (idempotent)."""
    existing = (await session.execute(
        select(func.count()).where(BroadcastRecipient.campaign_id == campaign.id)
    )).scalar_one()
    if existing:
        return existing
    leads = (await session.execute(
        apply_filter(select(Lead.id, Lead.whatsapp_phone, Lead.marketing_opt_out_at, Lead.consent_source),
                     campaign.organization_id, campaign.audience_filter)
    )).all()
    skipped = 0
    for lead_id, phone, opted_out, consent in leads:
        reason = "OPTED_OUT" if opted_out else ("NO_CONSENT" if not consent else None)
        skipped += bool(reason)
        session.add(BroadcastRecipient(
            campaign_id=campaign.id, organization_id=campaign.organization_id, lead_id=lead_id, phone=phone,
            status=RecipientStatus.SKIPPED if reason else RecipientStatus.PENDING, skip_reason=reason, variables={},
        ))
    campaign.total_recipients = len(leads)
    campaign.skipped_count = skipped
    await session.flush()
    return len(leads)


async def enqueue_dispatch(session: AsyncSession, campaign: BroadcastCampaign, delay_seconds: int = 0) -> None:
    job = await JobRepository(session).enqueue(
        JobType.BROADCAST_DISPATCH, {"campaign_id": str(campaign.id)}, max_attempts=10, delay_seconds=delay_seconds
    )
    campaign.dispatch_job_id = job.id


async def _sent_today(session: AsyncSession, org_id: uuid.UUID, cfg) -> int:
    since = local_day_start(cfg, utc_now())
    return (await session.execute(
        select(func.count(BroadcastRecipient.id)).where(
            BroadcastRecipient.organization_id == org_id, BroadcastRecipient.sent_at >= since
        )
    )).scalar_one()


async def dispatch_batch(session: AsyncSession, campaign_id: uuid.UUID) -> None:
    """One worker job = one batch. Re-enqueues itself until no PENDING recipients remain."""
    campaign = await session.get(BroadcastCampaign, campaign_id, with_for_update=True)
    if not campaign or campaign.status not in (CampaignStatus.SCHEDULED, CampaignStatus.SENDING):
        return
    now = utc_now()
    if campaign.status == CampaignStatus.SCHEDULED:
        campaign.status = CampaignStatus.SENDING
        campaign.started_at = now
        await materialize_recipients(session, campaign)
        await session.commit()

    cfg = await get_messaging_settings(session, campaign.organization_id)
    wait_until = next_allowed_time(cfg, now, campaign.ignore_quiet_hours)
    if wait_until:
        await enqueue_dispatch(session, campaign, int((wait_until - now).total_seconds()) + 5)
        await session.commit()
        return
    remaining_cap = cfg.daily_broadcast_cap - await _sent_today(session, campaign.organization_id, cfg)
    if remaining_cap <= 0:
        tomorrow = local_day_start(cfg, now + timedelta(days=1))
        campaign.paused_reason = "Daily sending limit reached; continues tomorrow."
        await enqueue_dispatch(session, campaign, int((tomorrow - now).total_seconds()) + 60)
        await session.commit()
        return
    campaign.paused_reason = None

    batch = (await session.execute(
        select(BroadcastRecipient)
        .where(BroadcastRecipient.campaign_id == campaign.id, BroadcastRecipient.status == RecipientStatus.PENDING)
        .order_by(BroadcastRecipient.created_at, BroadcastRecipient.id)
        .limit(min(settings.BROADCAST_BATCH_SIZE, remaining_cap))
    )).scalars().all()
    if not batch:
        campaign.status = CampaignStatus.COMPLETED
        campaign.completed_at = now
        await session.commit()
        return

    client = await WhatsAppClient.for_organization(campaign.organization_id, session)
    rate = min(campaign.send_rate_per_second or cfg.send_rate_per_second, settings.BROADCAST_MAX_RATE_PER_SECOND)
    interval = 1.0 / max(rate, 1)
    ctx = RenderContext(business_name=await business_name(session, campaign.organization_id))

    for rec in batch:
        lead = await session.get(Lead, rec.lead_id)
        if lead is None or lead.marketing_opt_out_at:
            rec.status, rec.skip_reason = RecipientStatus.SKIPPED, "OPTED_OUT" if lead else "DELETED"
            campaign.skipped_count += 1
            continue
        if await over_frequency_cap(session, lead, cfg):
            rec.status, rec.skip_reason = RecipientStatus.SKIPPED, "FREQUENCY_CAP"
            campaign.skipped_count += 1
            continue
        conv = await get_conversation(session, lead)
        rec.conversation_id, rec.attempts = conv.id, rec.attempts + 1
        try:
            result = await send_template(
                session, client, lead, conv, campaign.template_snapshot or {}, campaign.variable_mapping,
                campaign.header_media, ctx, "BROADCAST", campaign.id,
            )
        except ValueError as exc:  # missing media etc. → whole campaign problem
            campaign.status, campaign.paused_reason = CampaignStatus.PAUSED, str(exc)[:255]
            await session.commit()
            return
        if result.message is not None:
            await session.flush()
            rec.message_id = result.message.id
        if result.ok:
            rec.status, rec.whatsapp_message_id, rec.sent_at = RecipientStatus.SENT, result.wamid, utc_now()
            campaign.sent_count += 1
            if campaign.reply_handling == "HUMAN" and conv.mode == ConversationMode.AI_ACTIVE:
                conv.mode = ConversationMode.HUMAN_ACTIVE
        elif result.error_code == "MISSING_VARIABLES":
            rec.status, rec.skip_reason, rec.error_title = RecipientStatus.SKIPPED, "MISSING_VARIABLES", result.error_title
            campaign.skipped_count += 1
        elif result.retryable and rec.attempts < 3:
            rec.status = RecipientStatus.PENDING
            rec.error_code, rec.error_title = result.error_code, result.error_title
        else:
            rec.error_code, rec.error_title = result.error_code, result.error_title
            rec.status = (
                RecipientStatus.FAILED_FREQUENCY_CAP if result.error_code in FREQUENCY_CAP_CODES
                else RecipientStatus.FAILED_UNDELIVERABLE if result.error_code in UNDELIVERABLE_CODES
                else RecipientStatus.FAILED
            )
            if result.error_code == META_ERROR_USER_STOPPED_MARKETING:
                mark_opted_out(lead, OptOutSource.META_BLOCKED)
            campaign.failed_count += 1
        await session.commit()
        await asyncio.sleep(interval)

    attempts = campaign.sent_count + campaign.failed_count
    if attempts >= AUTO_PAUSE_MIN_ATTEMPTS and campaign.failed_count / attempts > AUTO_PAUSE_FAILURE_RATIO:
        campaign.status = CampaignStatus.PAUSED
        campaign.paused_reason = "Paused automatically: too many messages are failing. Check the template and your WhatsApp number."
        logger.warning("Campaign %s auto-paused (%s/%s failed)", campaign.id, campaign.failed_count, attempts)
    else:
        await enqueue_dispatch(session, campaign)
    await session.commit()


_STATUS_ORDER = {RecipientStatus.SENT: 1, RecipientStatus.DELIVERED: 2, RecipientStatus.READ: 3}


async def on_delivery_status(session: AsyncSession, wamid: str, status: str, error_codes: list[str]) -> None:
    """Called from the WhatsApp status job. Keeps recipient + campaign counters in step."""
    rec = (await session.execute(
        select(BroadcastRecipient).where(BroadcastRecipient.whatsapp_message_id == wamid)
    )).scalars().first()
    if not rec:
        return
    campaign = await session.get(BroadcastCampaign, rec.campaign_id)
    now = utc_now()
    status = status.upper()
    if status in ("DELIVERED", "READ"):
        new = RecipientStatus.DELIVERED if status == "DELIVERED" else RecipientStatus.READ
        if _STATUS_ORDER.get(rec.status, 0) >= _STATUS_ORDER[new]:
            return
        if rec.delivered_at is None:
            rec.delivered_at = now
            campaign.delivered_count += 1
        if new == RecipientStatus.READ and rec.read_at is None:
            rec.read_at = now
            campaign.read_count += 1
        rec.status = new
    elif status == "FAILED" and rec.status in (RecipientStatus.SENT, RecipientStatus.SENDING):
        code = error_codes[0] if error_codes else None
        rec.error_code = code
        rec.status = (
            RecipientStatus.FAILED_FREQUENCY_CAP if code in FREQUENCY_CAP_CODES
            else RecipientStatus.FAILED_UNDELIVERABLE if code in UNDELIVERABLE_CODES
            else RecipientStatus.FAILED
        )
        campaign.sent_count = max(campaign.sent_count - 1, 0)
        campaign.failed_count += 1


async def on_inbound_reply(session: AsyncSession, lead_id: uuid.UUID) -> None:
    """Attribute a reply to the latest campaign that reached this lead within the attribution window."""
    since = utc_now() - timedelta(hours=settings.CAMPAIGN_REPLY_ATTRIBUTION_HOURS)
    rec = (await session.execute(
        select(BroadcastRecipient)
        .where(BroadcastRecipient.lead_id == lead_id, BroadcastRecipient.sent_at >= since,
               BroadcastRecipient.replied_at.is_(None))
        .order_by(BroadcastRecipient.sent_at.desc()).limit(1)
    )).scalars().first()
    if rec:
        rec.replied_at = utc_now()
        await session.execute(
            update(BroadcastCampaign).where(BroadcastCampaign.id == rec.campaign_id)
            .values(replied_count=BroadcastCampaign.replied_count + 1)
        )


async def start_due_campaigns(session: AsyncSession) -> int:
    """Scheduler tick: hand scheduled campaigns whose time has come to the dispatcher."""
    due = (await session.execute(
        select(BroadcastCampaign).where(
            BroadcastCampaign.status == CampaignStatus.SCHEDULED,
            BroadcastCampaign.scheduled_at <= utc_now(),
            BroadcastCampaign.dispatch_job_id.is_(None),
        ).limit(20)
    )).scalars().all()
    for c in due:
        await enqueue_dispatch(session, c)
    return len(due)


def recipient_counts_sql(campaign_id: uuid.UUID):
    return select(BroadcastRecipient.status, func.count()).where(
        BroadcastRecipient.campaign_id == campaign_id
    ).group_by(BroadcastRecipient.status)


async def campaign_messages(session: AsyncSession, campaign_id: uuid.UUID) -> list[Message]:
    return list((await session.execute(select(Message).where(Message.origin_id == campaign_id))).scalars().all())


def snapshot_template(template: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "name", "language", "category", "status", "header_format", "header_text", "body_text", "footer_text", "buttons")
    return {k: template.get(k) for k in keys}
