"""Durable PostgreSQL-backed background job worker process."""

import asyncio
import os
import socket
import traceback
from typing import Any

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
from app.services.notifications.web_push import handle_dispatch_web_push


class BackgroundWorker:
    """Worker process that continuously claims and executes background jobs."""

    def __init__(
        self,
        worker_id: str | None = None,
        poll_interval: float = settings.WORKER_POLL_INTERVAL_SECONDS,
        max_concurrent_jobs: int = settings.WORKER_MAX_CONCURRENT_JOBS,
        shutdown_timeout: float = 30.0,
        session_factory: Any = async_session_factory,
    ):
        self.worker_id = worker_id or f"worker_{socket.gethostname()}_{os.getpid()}"
        self.poll_interval = poll_interval
        self.max_concurrent_jobs = max(1, max_concurrent_jobs)
        self.shutdown_timeout = shutdown_timeout
        self.session_factory = session_factory
        self._running = False
        self._active_tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        """Start the background worker loop with bounded concurrency."""
        self._running = True
        logger.info(
            "Starting background worker '%s' (poll=%ss, max_concurrent=%s)...",
            self.worker_id,
            self.poll_interval,
            self.max_concurrent_jobs,
        )

        loop = asyncio.get_running_loop()
        next_tick = 0.0
        while self._running:
            try:
                if loop.time() >= next_tick:
                    next_tick = loop.time() + settings.SCHEDULER_TICK_SECONDS
                    await scheduler_tick()

                claimed_any = False
                while self._running and len(self._active_tasks) < self.max_concurrent_jobs:
                    claimed = await self._claim_next_job()
                    if not claimed:
                        break
                    claimed_any = True
                    job_id, job_type, payload = claimed
                    task = asyncio.create_task(self._execute_job(job_id, job_type, payload))
                    self._active_tasks.add(task)
                    task.add_done_callback(self._active_tasks.discard)

                if not self._running:
                    break

                # Wait when all concurrency slots are busy or the queue is empty
                if self._active_tasks and (len(self._active_tasks) >= self.max_concurrent_jobs or not claimed_any):
                    await asyncio.wait(
                        self._active_tasks,
                        timeout=self.poll_interval,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                elif not claimed_any:
                    await asyncio.sleep(self.poll_interval)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Unexpected worker loop error: %s", exc, exc_info=True)
                await asyncio.sleep(self.poll_interval)

        await self._drain_active_tasks()
        logger.info("Background worker '%s' stopped gracefully.", self.worker_id)

    def stop(self) -> None:
        """Signal worker to terminate gracefully."""
        logger.info("Stopping worker '%s'...", self.worker_id)
        self._running = False

    async def _drain_active_tasks(self) -> None:
        """Wait for in-flight jobs to finish before shutting down."""
        if not self._active_tasks:
            return
        logger.info("Draining %s in-flight job(s) for '%s'...", len(self._active_tasks), self.worker_id)
        done, pending = await asyncio.wait(self._active_tasks, timeout=self.shutdown_timeout)
        if pending:
            logger.warning("Cancelling %s job(s) that exceeded shutdown timeout.", len(pending))
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    async def _claim_next_job(self) -> tuple[Any, str, dict[str, Any]] | None:
        """Claim a single eligible job from PostgreSQL in a short transaction."""
        async with self.session_factory() as session:
            job_repo = JobRepository(session)
            job: BackgroundJob | None = await job_repo.claim_job(
                worker_id=self.worker_id,
                lock_duration_seconds=settings.WORKER_JOB_LOCK_TIMEOUT_SECONDS,
            )

            if not job:
                return None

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

        logger.info("Claimed job %s [type=%s, attempt=%s]", job_id, job_type, payload["_attempt"])
        return job_id, job_type, payload

    async def _execute_job(self, job_id: Any, job_type: str, payload: dict[str, Any]) -> None:
        """Execute a claimed job in an isolated database session."""
        async with self.session_factory() as session:
            job_repo = JobRepository(session)
            try:
                await self._dispatch_job(session, job_type, payload)
                await job_repo.complete_job(job_id)
                await session.commit()
                logger.info("Job %s completed successfully", job_id)
            except Exception as exc:
                error_trace = traceback.format_exc()
                logger.error("Error executing job %s: %s", job_id, exc)
                await session.rollback()

                async with self.session_factory() as error_session:
                    err_repo = JobRepository(error_session)
                    await err_repo.fail_job(job_id, error_details=error_trace)
                    await error_session.commit()

    async def _dispatch_job(self, session: Any, job_type: str, payload: dict[str, Any]) -> None:
        """Route a job payload to its registered handler."""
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
        elif job_type == JobType.DISPATCH_WEB_PUSH:
            await handle_dispatch_web_push(session, payload)
        else:
            logger.warning("Unrecognized job type: %s", job_type)

    async def _process_next_job(self) -> bool:
        """Claim and execute a single job sequentially (used by tests/helpers)."""
        claimed = await self._claim_next_job()
        if not claimed:
            return False
        job_id, job_type, payload = claimed
        await self._execute_job(job_id, job_type, payload)
        return True
