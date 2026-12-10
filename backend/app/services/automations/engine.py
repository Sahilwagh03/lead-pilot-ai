"""Follow-up sequences: enroll on triggers, run steps on schedule, exit on reply/status/opt-out."""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger
from app.jobs.types import JobType
from app.models.base import utc_now
from app.models.conversation import Conversation
from app.models.lead import Lead
from app.models.meeting import LeadMeeting
from app.models.phase3 import (
    AutomationEnrollment,
    AutomationSequence,
    AutomationStep,
    EnrollmentStatus,
    TriggerType,
)
from app.repositories.job_repository import JobRepository
from app.services.broadcasts.audience import apply_filter
from app.services.messaging.quiet_hours import next_allowed_time
from app.services.messaging.sender import business_name, fill_text, get_conversation, send_template, send_text, window_open
from app.services.messaging.settings_service import get_messaging_settings
from app.services.messaging.template_renderer import RenderContext
from app.services.whatsapp.client import WhatsAppClient

DEFAULT_EXIT = {"on_reply": True, "on_statuses": ["CONVERTED", "LOST", "SPAM"], "on_meeting_booked": False}


def _exit(seq: AutomationSequence) -> dict[str, Any]:
    return {**DEFAULT_EXIT, **(seq.exit_rules or {})}


def _enabled() -> bool:
    return settings.AUTOMATIONS_ENABLED


async def _active_sequences(session: AsyncSession, org_id: uuid.UUID, trigger: str) -> list[AutomationSequence]:
    return list((await session.execute(
        select(AutomationSequence).where(
            AutomationSequence.organization_id == org_id,
            AutomationSequence.is_active.is_(True),
            AutomationSequence.trigger_type == trigger,
        )
    )).scalars().all())


async def _passes_entry(session: AsyncSession, seq: AutomationSequence, lead: Lead) -> bool:
    if lead.marketing_opt_out_at or not lead.whatsapp_phone:
        return False
    f = {**(seq.entry_filter or {}), "lead_ids": [str(lead.id)]}
    q = apply_filter(select(Lead.id), seq.organization_id, f)
    return (await session.execute(q)).first() is not None


def _schedule_time(armed_at: datetime, step: AutomationStep) -> datetime:
    return armed_at + timedelta(minutes=step.delay_minutes)


async def _schedule_step(session: AsyncSession, enr: AutomationEnrollment, step: AutomationStep, run_at: datetime) -> None:
    now = utc_now()
    delay = max(int((run_at - now).total_seconds()), 0)
    job = await JobRepository(session).enqueue(
        JobType.AUTOMATION_RUN_STEP,
        {"enrollment_id": str(enr.id), "position": step.position},
        max_attempts=4,
        delay_seconds=delay,
    )
    enr.step_job_id, enr.next_run_at, enr.current_position = job.id, run_at, step.position


async def enroll(
    session: AsyncSession,
    seq: AutomationSequence,
    lead: Lead,
    *,
    armed_at: datetime | None = None,
    meeting: LeadMeeting | None = None,
    occurrence: date | None = None,
    check_entry: bool = True,
) -> AutomationEnrollment | None:
    if not seq.steps or lead.marketing_opt_out_at:
        return None
    if check_entry and not await _passes_entry(session, seq, lead):
        return None
    already = (await session.execute(
        select(AutomationEnrollment.id).where(
            AutomationEnrollment.sequence_id == seq.id,
            AutomationEnrollment.lead_id == lead.id,
            AutomationEnrollment.status == EnrollmentStatus.ACTIVE,
        )
    )).first()
    if already:
        return None
    anchor = armed_at or utc_now()
    if meeting is not None and (seq.trigger_config or {}).get("anchor") == "MEETING_START":
        anchor = meeting.start_time
    now = utc_now()
    steps = sorted(seq.steps, key=lambda s: s.position)
    # Skip steps whose time has already passed (e.g. a 24h reminder for a meeting booked 2h before).
    upcoming = [s for s in steps if _schedule_time(anchor, s) >= now - timedelta(minutes=5)]
    if not upcoming:
        return None
    enr = AutomationEnrollment(
        organization_id=seq.organization_id, sequence_id=seq.id, lead_id=lead.id,
        meeting_id=meeting.id if meeting else None, occurrence_date=occurrence,
        status=EnrollmentStatus.ACTIVE, armed_at=anchor, history=[], current_position=upcoming[0].position,
    )
    try:
        async with session.begin_nested():
            session.add(enr)
            await session.flush()
    except IntegrityError:
        return None
    await _schedule_step(session, enr, upcoming[0], max(_schedule_time(anchor, upcoming[0]), now))
    seq.enrolled_count += 1
    return enr


async def cancel(session: AsyncSession, enr: AutomationEnrollment, reason: str) -> None:
    if enr.status != EnrollmentStatus.ACTIVE:
        return
    enr.status, enr.cancel_reason, enr.next_run_at = EnrollmentStatus.CANCELLED, reason, None
    enr.history = [*(enr.history or []), {"at": utc_now().isoformat(), "event": "cancelled", "reason": reason}]
    values: dict[str, Any] = {"cancelled_count": AutomationSequence.cancelled_count + 1}
    if reason == "REPLIED":
        values["replied_count"] = AutomationSequence.replied_count + 1
    await session.execute(update(AutomationSequence).where(AutomationSequence.id == enr.sequence_id).values(**values))


async def _active_for_lead(session: AsyncSession, lead_id: uuid.UUID) -> list[tuple[AutomationEnrollment, AutomationSequence]]:
    return list((await session.execute(
        select(AutomationEnrollment, AutomationSequence)
        .join(AutomationSequence, AutomationSequence.id == AutomationEnrollment.sequence_id)
        .where(AutomationEnrollment.lead_id == lead_id, AutomationEnrollment.status == EnrollmentStatus.ACTIVE)
    )).all())


# ── Hooks called from the rest of the app ────────────────────────────────────


async def on_inbound_message(session: AsyncSession, lead: Lead) -> None:
    for enr, seq in await _active_for_lead(session, lead.id):
        if _exit(seq).get("on_reply", True) and seq.trigger_type != TriggerType.MEETING_BOOKED:
            await cancel(session, enr, "REPLIED")


async def on_opt_out(session: AsyncSession, lead: Lead) -> None:
    for enr, _ in await _active_for_lead(session, lead.id):
        await cancel(session, enr, "OPTED_OUT")


async def on_status_changed(session: AsyncSession, lead: Lead, new_status: str) -> None:
    if not _enabled() or not lead.organization_id:
        return
    for enr, seq in await _active_for_lead(session, lead.id):
        if new_status in (_exit(seq).get("on_statuses") or []):
            await cancel(session, enr, f"STATUS_{new_status}")
    for seq in await _active_sequences(session, lead.organization_id, TriggerType.STATUS_CHANGED):
        targets = (seq.trigger_config or {}).get("to_statuses") or []
        if new_status in targets:
            await enroll(session, seq, lead)


async def on_meeting_booked(session: AsyncSession, meeting: LeadMeeting) -> None:
    if not _enabled():
        return
    lead = await session.get(Lead, meeting.lead_id)
    if not lead:
        return
    for enr, seq in await _active_for_lead(session, lead.id):
        if _exit(seq).get("on_meeting_booked"):
            await cancel(session, enr, "MEETING_BOOKED")
    for seq in await _active_sequences(session, meeting.organization_id, TriggerType.MEETING_BOOKED):
        await enroll(session, seq, lead, meeting=meeting)


async def on_meeting_cancelled(session: AsyncSession, meeting_id: uuid.UUID) -> None:
    rows = (await session.execute(
        select(AutomationEnrollment).where(
            AutomationEnrollment.meeting_id == meeting_id, AutomationEnrollment.status == EnrollmentStatus.ACTIVE
        )
    )).scalars().all()
    for enr in rows:
        await cancel(session, enr, "MEETING_CANCELLED")


# ── Scheduler scans ──────────────────────────────────────────────────────────


async def scan_no_reply(session: AsyncSession) -> int:
    """Leads that went quiet for N hours after our last message."""
    if not _enabled():
        return 0
    seqs = (await session.execute(
        select(AutomationSequence).where(
            AutomationSequence.is_active.is_(True), AutomationSequence.trigger_type == TriggerType.NO_REPLY
        )
    )).scalars().all()
    count = 0
    now = utc_now()
    for seq in seqs:
        hours = int((seq.trigger_config or {}).get("hours", 24))
        cutoff = now - timedelta(hours=hours)
        horizon = cutoff - timedelta(days=3)  # don't wake up very old conversations
        candidates = (await session.execute(
            select(Lead)
            .join(Conversation, Conversation.lead_id == Lead.id)
            .where(
                Lead.organization_id == seq.organization_id,
                Lead.marketing_opt_out_at.is_(None),
                Conversation.last_message_at <= cutoff,
                Conversation.last_message_at >= horizon,
                Conversation.last_customer_message_at.is_not(None),
                Conversation.last_message_at > Conversation.last_customer_message_at,  # we spoke last
                ~exists().where(and_(
                    AutomationEnrollment.sequence_id == seq.id,
                    AutomationEnrollment.lead_id == Lead.id,
                    AutomationEnrollment.created_at >= Conversation.last_customer_message_at,
                )),
            ).limit(200)
        )).scalars().all()
        for lead in candidates:
            if await enroll(session, seq, lead):
                count += 1
    return count


def _next_occurrence(value: str, offset_days: int, yearly: bool, today: date) -> date | None:
    try:
        d = date.fromisoformat(str(value)[:10])
    except ValueError:
        return None
    if yearly:
        for year in (today.year, today.year + 1):
            try:
                target = d.replace(year=year) + timedelta(days=offset_days)
            except ValueError:  # 29 Feb
                target = date(year, 3, 1) + timedelta(days=offset_days)
            if target >= today:
                return target
        return None
    target = d + timedelta(days=offset_days)
    return target if target >= today else None


async def scan_custom_dates(session: AsyncSession) -> int:
    """Birthday / anniversary / renewal style triggers. Enroll on the day, at the configured local time."""
    if not _enabled():
        return 0
    seqs = (await session.execute(
        select(AutomationSequence).where(
            AutomationSequence.is_active.is_(True), AutomationSequence.trigger_type == TriggerType.CUSTOM_DATE
        )
    )).scalars().all()
    count = 0
    for seq in seqs:
        cfg = seq.trigger_config or {}
        key = cfg.get("field_key")
        if not key:
            continue
        ms = await get_messaging_settings(session, seq.organization_id)
        tz = ZoneInfo(ms.timezone or "Asia/Kolkata")
        today = utc_now().astimezone(tz).date()
        hh, mm = (cfg.get("send_time") or "10:00").split(":")
        leads = (await session.execute(
            select(Lead).where(
                Lead.organization_id == seq.organization_id,
                Lead.marketing_opt_out_at.is_(None),
                Lead.custom_fields[key].as_string().is_not(None),
            )
        )).scalars().all()
        for lead in leads:
            occ = _next_occurrence((lead.custom_fields or {}).get(key), int(cfg.get("offset_days", 0)),
                                   bool(cfg.get("yearly", True)), today)
            if occ != today:
                continue
            armed = datetime.combine(occ, time(int(hh), int(mm)), tz).astimezone(ZoneInfo("UTC"))
            if await enroll(session, seq, lead, armed_at=max(armed, utc_now()), occurrence=occ):
                count += 1
    return count


# ── Step execution ───────────────────────────────────────────────────────────


async def run_step(session: AsyncSession, enrollment_id: uuid.UUID, position: int) -> None:
    enr = await session.get(AutomationEnrollment, enrollment_id, with_for_update=True)
    if not enr or enr.status != EnrollmentStatus.ACTIVE or enr.current_position != position:
        return
    seq = await session.get(AutomationSequence, enr.sequence_id)
    lead = await session.get(Lead, enr.lead_id)
    if not seq or not lead or not seq.is_active:
        await cancel(session, enr, "SEQUENCE_PAUSED" if seq and lead else "DELETED")
        return
    if lead.marketing_opt_out_at:
        await cancel(session, enr, "OPTED_OUT")
        return
    steps = sorted(seq.steps, key=lambda s: s.position)
    step = next((s for s in steps if s.position == position), None)
    if step is None:
        enr.status = EnrollmentStatus.COMPLETED
        return
    now = utc_now()
    cfg = await get_messaging_settings(session, seq.organization_id)
    wait_until = next_allowed_time(cfg, now, seq.ignore_quiet_hours)
    if wait_until:
        await _schedule_step(session, enr, step, wait_until)
        return

    conv = await get_conversation(session, lead)
    enr.conversation_id = conv.id
    client = await WhatsAppClient.for_organization(seq.organization_id, session)
    ctx = RenderContext(business_name=await business_name(session, seq.organization_id))
    if enr.meeting_id:
        meeting = await session.get(LeadMeeting, enr.meeting_id)
        if meeting:
            local = meeting.start_time.astimezone(ZoneInfo(cfg.timezone or "Asia/Kolkata"))
            ctx.meeting_time, ctx.meeting_link = local.strftime("%a %d %b, %I:%M %p"), meeting.meet_link

    is_open = window_open(conv, now)
    kind = step.message_kind
    event: dict[str, Any] = {"at": now.isoformat(), "position": position}
    result = None
    if kind == "TEXT" or (kind == "TEXT_OR_TEMPLATE" and is_open):
        if not is_open:
            event["event"] = "skipped_window_closed"
            if not step.skip_if_window_closed:
                enr.status, enr.last_error = EnrollmentStatus.FAILED, "24-hour window closed; add a template step."
        else:
            result = await send_text(session, client, lead, conv, fill_text(step.text_body or "", lead, ctx),
                                     "AUTOMATION", seq.id)
    elif step.template_snapshot:
        result = await send_template(session, client, lead, conv, step.template_snapshot, step.variable_mapping,
                                     step.header_media, ctx, "AUTOMATION", seq.id)
    else:
        event["event"] = "skipped_no_template"

    if result is not None:
        event["event"] = "sent" if result.ok else "failed"
        if not result.ok:
            event["error"] = result.error_title
            if result.retryable:
                enr.history = [*(enr.history or []), event]
                raise RuntimeError(f"Retryable send failure: {result.error_title}")  # worker retries the job
            enr.last_error = result.error_title
    enr.history = [*(enr.history or []), event]
    if enr.status != EnrollmentStatus.ACTIVE:
        return
    following = [s for s in steps if s.position > position]
    if not following:
        enr.status, enr.next_run_at = EnrollmentStatus.COMPLETED, None
        seq.completed_count += 1
        return
    nxt = following[0]
    await _schedule_step(session, enr, nxt, max(_schedule_time(enr.armed_at, nxt), utc_now()))
    logger.info("Enrollment %s ran step %s; next at %s", enr.id, position, enr.next_run_at)


async def enroll_manual(session: AsyncSession, seq: AutomationSequence, lead_ids: list[uuid.UUID]) -> int:
    count = 0
    for lid in lead_ids[:1000]:
        lead = await session.get(Lead, lid)
        if lead and lead.organization_id == seq.organization_id and await enroll(session, seq, lead, check_entry=False):
            count += 1
    return count
