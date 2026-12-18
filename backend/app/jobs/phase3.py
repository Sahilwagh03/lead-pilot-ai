"""Worker handlers + scheduler tick for imports, broadcasts and follow-ups."""

import time
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session_factory
from app.core.logging import logger
from app.models.phase3 import ContactImport, ImportStatus
from app.repositories.job_repository import JobRepository
from app.services.automations import engine as automation_engine
from app.services.broadcasts import service as broadcast_service
from app.services.imports import service as import_service

_last_purge = 0.0


async def handle_import_parse(session: AsyncSession, payload: dict[str, Any]) -> None:
    imp = await session.get(ContactImport, uuid.UUID(payload["import_id"]))
    if not imp or imp.status != ImportStatus.PARSING:
        return
    try:
        if imp.source_text and not imp.headers:
            parsed = await import_service.extract_contacts(imp.source_text)
            if not parsed.rows:
                imp.status, imp.error = ImportStatus.FAILED, "No phone numbers were found in this text."
                await session.commit()
                return
            await import_service.store_parsed(session, imp, parsed)
            imp.source_text = None
        rows = await _sample_rows(session, imp.id)
        suggestion, used_ai = await import_service.suggest_mapping(imp.headers, rows)
        imp.ai_suggestions = {**suggestion.model_dump(), "used_ai": used_ai}
        imp.column_mapping = [c.model_dump() for c in suggestion.columns]
        imp.default_country_code = suggestion.default_country_code
        if sum(1 for c in imp.column_mapping if c["target"] == "whatsapp_phone") == 1:
            await import_service.validate_rows(session, imp)
        imp.status = ImportStatus.NEEDS_MAPPING
    except Exception as exc:
        logger.error("Import %s parse failed: %s", imp.id, exc, exc_info=True)
        imp.status, imp.error = ImportStatus.FAILED, "We couldn't read this list. Try a different file."
    await session.commit()


async def _sample_rows(session: AsyncSession, import_id: uuid.UUID) -> list[list[str]]:
    from sqlalchemy import select

    from app.models.phase3 import ContactImportRow

    res = await session.execute(
        select(ContactImportRow.raw).where(ContactImportRow.import_id == import_id)
        .order_by(ContactImportRow.row_number).limit(import_service.SAMPLE_ROWS)
    )
    return [r[0] for r in res.all()]


async def handle_import_run(session: AsyncSession, payload: dict[str, Any]) -> None:
    imp = await session.get(ContactImport, uuid.UUID(payload["import_id"]))
    if not imp or imp.status != ImportStatus.IMPORTING:
        return
    try:
        await import_service.run_import(session, imp)
        try:
            from app.models.notification import NotificationPriority, NotificationType
            from app.services.notifications import NotificationService

            async with session.begin_nested():
                await NotificationService.emit(
                    session,
                    organization_id=imp.organization_id,
                    type=NotificationType.IMPORT_COMPLETED,
                    priority=NotificationPriority.NORMAL,
                    title="Lead Import Completed",
                    body=f"Lead import finished ({imp.created_count} created, {imp.updated_count} updated).",
                    entity_type="import",
                    entity_id=str(imp.id),
                    action_url="/dashboard/leads",
                )
            await session.commit()
        except Exception as exc:
            logger.warning("Import completion notification failed for %s: %s", imp.id, exc)
    except Exception:
        await session.rollback()
        imp = await session.get(ContactImport, uuid.UUID(payload["import_id"]))
        if imp and (payload.get("_attempt", 1) >= payload.get("_max_attempts", 3)):
            imp.status, imp.error = ImportStatus.FAILED, "The import stopped partway. Leads created so far are kept."
            try:
                from app.models.notification import NotificationPriority, NotificationType
                from app.services.notifications import NotificationService

                await NotificationService.emit(
                    session,
                    organization_id=imp.organization_id,
                    type=NotificationType.IMPORT_COMPLETED,
                    priority=NotificationPriority.HIGH,
                    title="Lead Import Failed",
                    body=imp.error,
                    entity_type="import",
                    entity_id=str(imp.id),
                    action_url="/dashboard/leads",
                )
            except Exception as exc:
                logger.warning("Import failure notification failed for %s: %s", imp.id, exc)
            await session.commit()
        raise


async def handle_broadcast_dispatch(session: AsyncSession, payload: dict[str, Any]) -> None:
    await broadcast_service.dispatch_batch(session, uuid.UUID(payload["campaign_id"]))


async def handle_automation_step(session: AsyncSession, payload: dict[str, Any]) -> None:
    await automation_engine.run_step(session, uuid.UUID(payload["enrollment_id"]), int(payload["position"]))
    await session.commit()


_SCHEDULER_ADVISORY_LOCK_KEY = 918273645


async def scheduler_tick() -> None:
    """Runs every SCHEDULER_TICK_SECONDS in the worker; only finds due work and enqueues/arms it."""
    global _last_purge
    async with async_session_factory() as session:
        try:
            bind = session.bind
            if bind and bind.dialect.name == "postgresql":
                got_lock = (
                    await session.execute(
                        text("SELECT pg_try_advisory_xact_lock(:key)"),
                        {"key": _SCHEDULER_ADVISORY_LOCK_KEY},
                    )
                ).scalar_one()
                if not got_lock:
                    return

            if settings.BROADCASTS_ENABLED:
                await broadcast_service.start_due_campaigns(session)
            if settings.AUTOMATIONS_ENABLED:
                await automation_engine.scan_no_reply(session)
                await automation_engine.scan_custom_dates(session)
            if time.monotonic() - _last_purge > 6 * 3600:
                _last_purge = time.monotonic()
                await import_service.purge_old_rows(session, settings.LEAD_IMPORT_ROW_RETENTION_DAYS)
                pruned = await JobRepository(session).prune_completed_jobs(older_than_days=7, batch_size=2000)
                if pruned:
                    logger.info("Pruned %s completed background jobs older than 7 days.", pruned)
            await session.commit()
        except Exception as exc:
            await session.rollback()
            logger.error("Scheduler tick failed: %s", exc, exc_info=True)
