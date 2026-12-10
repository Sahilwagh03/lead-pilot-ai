"""Durable PostgreSQL-backed background job worker process."""

import asyncio
import os
import socket
import traceback

from app.core.config import settings
from app.core.database import async_session_factory
from app.core.logging import logger
from app.jobs.handlers import (
    handle_instagram_message_job,
    handle_whatsapp_message_job,
    handle_whatsapp_status_job,
)
from app.jobs.phase3 import (
    handle_automation_step,
    handle_broadcast_dispatch,
    handle_import_parse,
    handle_import_run,
    scheduler_tick,
)
from app.jobs.types import JobType
from app.models.background_job import BackgroundJob
from app.repositories.job_repository import JobRepository


class BackgroundWorker:
    """Worker process that continuously claims and executes background jobs."""

    def __init__(
        self,
        worker_id: str | None = None,
        poll_interval: float = settings.WORKER_POLL_INTERVAL_SECONDS,
    ):
        self.worker_id = worker_id or f"worker_{socket.gethostname()}_{os.getpid()}"
        self.poll_interval = poll_interval
        self._running = False

    async def start(self) -> None:
        """Start the background worker loop."""
        self._running = True
        logger.info("Starting background worker '%s' (poll interval: %ss)...", self.worker_id, self.poll_interval)

        loop = asyncio.get_running_loop()
        next_tick = 0.0
        while self._running:
            try:
                if loop.time() >= next_tick:
                    next_tick = loop.time() + settings.SCHEDULER_TICK_SECONDS
                    await scheduler_tick()
                job_processed = await self._process_next_job()
                if not job_processed:
                    await asyncio.sleep(self.poll_interval)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Unexpected worker loop error: %s", exc, exc_info=True)
                await asyncio.sleep(self.poll_interval)

        logger.info("Background worker '%s' stopped gracefully.", self.worker_id)

    def stop(self) -> None:
        """Signal worker to terminate gracefully."""
        logger.info("Stopping worker '%s'...", self.worker_id)
        self._running = False

    async def _process_next_job(self) -> bool:
        """Claim a single eligible job from PostgreSQL and execute it."""
        async with async_session_factory() as session:
            job_repo = JobRepository(session)
            job: BackgroundJob | None = await job_repo.claim_job(
                worker_id=self.worker_id,
                lock_duration_seconds=settings.WORKER_JOB_LOCK_TIMEOUT_SECONDS,
            )

            if not job:
                return False

            job_id = job.id
            job_type = job.job_type
            # Attempt info lets handlers act differently on the last retry (e.g. keep the
            # customer's message for a human instead of losing it to the dead-letter queue).
            payload = {
                **(job.payload or {}),
                "_attempt": job.attempts,
                "_max_attempts": job.max_attempts,
            }
            await session.commit()

        logger.info("Claimed job %s [type=%s, attempt=%s]", job_id, job_type, job.attempts)

        # Execute job in fresh session
        async with async_session_factory() as session:
            job_repo = JobRepository(session)
            try:
                if job_type in [JobType.PROCESS_WHATSAPP_MESSAGE, "PROCESS_WHATSAPP_MESSAGE"]:
                    await handle_whatsapp_message_job(session, payload)
                elif job_type in [JobType.PROCESS_INSTAGRAM_MESSAGE, "PROCESS_INSTAGRAM_MESSAGE"]:
                    await handle_instagram_message_job(session, payload)
                elif job_type in [JobType.PROCESS_WHATSAPP_STATUS, "PROCESS_WHATSAPP_STATUS"]:
                    await handle_whatsapp_status_job(session, payload)
                elif job_type == JobType.LEAD_IMPORT_PARSE:
                    await handle_import_parse(session, payload)
                elif job_type == JobType.LEAD_IMPORT_RUN:
                    await handle_import_run(session, payload)
                elif job_type == JobType.BROADCAST_DISPATCH:
                    await handle_broadcast_dispatch(session, payload)
                elif job_type == JobType.AUTOMATION_RUN_STEP:
                    await handle_automation_step(session, payload)
                else:
                    logger.warning("Unrecognized job type: %s", job_type)

                # Mark job completed
                await job_repo.complete_job(job_id)
                await session.commit()
                logger.info("Job %s completed successfully", job_id)
                return True

            except Exception as exc:
                error_trace = traceback.format_exc()
                logger.error("Error executing job %s: %s", job_id, exc)
                await session.rollback()

                # Mark failed with exponential backoff
                async with async_session_factory() as error_session:
                    err_repo = JobRepository(error_session)
                    await err_repo.fail_job(job_id, error_details=error_trace)
                    await error_session.commit()
                return True
