"""PostgreSQL-backed background job queue repository supporting locking and retries."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.background_job import BackgroundJob, JobStatus
from app.models.base import utc_now
from app.repositories.base import BaseRepository


class JobRepository(BaseRepository[BackgroundJob]):
    def __init__(self, session: AsyncSession):
        super().__init__(BackgroundJob, session)

    async def enqueue(
        self,
        job_type: str,
        payload: dict[str, Any],
        conversation_id: uuid.UUID | None = None,
        max_attempts: int = 5,
        delay_seconds: int = 0,
    ) -> BackgroundJob:
        """Enqueue a background job with durable PostgreSQL persistence."""
        now = utc_now()
        next_run = now + timedelta(seconds=delay_seconds) if delay_seconds > 0 else now

        job = BackgroundJob(
            job_type=job_type,
            payload=payload,
            status=JobStatus.PENDING,
            attempts=0,
            max_attempts=max_attempts,
            next_run_time=next_run,
            conversation_id=conversation_id,
        )
        self.session.add(job)
        await self.session.flush()
        return job

    create_job = enqueue

    async def claim_job(
        self,
        worker_id: str,
        lock_duration_seconds: int = 120,
    ) -> BackgroundJob | None:
        """Atomically claim the next eligible job.

        Prevents duplicate processing and maintains per-conversation ordering.
        """
        now = utc_now()
        lock_expiry = now + timedelta(seconds=lock_duration_seconds)

        # Identify conversations that currently have an active running job to preserve ordering
        active_conversations_subquery = (
            select(BackgroundJob.conversation_id)
            .where(
                BackgroundJob.status == JobStatus.RUNNING,
                BackgroundJob.lock_expiry > now,
                BackgroundJob.conversation_id.is_not(None),
            )
            .scalar_subquery()
        )

        # Select candidate job: either PENDING with next_run_time <= now, or expired lock recovery
        query = (
            select(BackgroundJob)
            .where(
                or_(
                    BackgroundJob.status == JobStatus.PENDING,
                    (BackgroundJob.status == JobStatus.RUNNING) & (BackgroundJob.lock_expiry <= now),
                ),
                BackgroundJob.next_run_time <= now,
                or_(
                    BackgroundJob.conversation_id.is_(None),
                    ~BackgroundJob.conversation_id.in_(active_conversations_subquery),
                ),
            )
            .order_by(BackgroundJob.next_run_time.asc())
            .limit(1)
        )

        # Check if database supports FOR UPDATE SKIP LOCKED (PostgreSQL)
        bind = self.session.bind
        dialect_name = bind.dialect.name if bind else ""
        if dialect_name == "postgresql":
            query = query.with_for_update(skip_locked=True)

        result = await self.session.execute(query)
        job = result.scalars().first()

        if job:
            job.status = JobStatus.RUNNING
            job.lock_owner = worker_id
            job.lock_expiry = lock_expiry
            job.attempts += 1
            await self.session.flush()

        return job

    async def complete_job(self, job_id: uuid.UUID) -> None:
        """Mark job as successfully completed."""
        job = await self.get_by_id(job_id)
        if job:
            job.status = JobStatus.COMPLETED
            job.lock_owner = None
            job.lock_expiry = None
            await self.session.flush()

    async def fail_job(
        self,
        job_id: uuid.UUID,
        error_details: str,
        base_backoff_seconds: int = 5,
    ) -> None:
        """Record job failure with exponential backoff or dead-letter transition."""
        job = await self.get_by_id(job_id)
        if not job:
            return

        job.error_details = error_details[:2000]
        job.lock_owner = None
        job.lock_expiry = None

        if job.attempts >= job.max_attempts:
            job.status = JobStatus.DEAD_LETTER
        else:
            job.status = JobStatus.PENDING
            # Exponential backoff: base * (2 ^ (attempts - 1))
            delay = base_backoff_seconds * (2 ** (job.attempts - 1))
            job.next_run_time = utc_now() + timedelta(seconds=delay)

        await self.session.flush()

    async def prune_completed_jobs(
        self,
        older_than_days: int = 7,
        batch_size: int = 1000,
    ) -> int:
        """Delete old COMPLETED jobs in bounded batches to keep claim_job() fast."""
        cutoff = utc_now() - timedelta(days=older_than_days)
        ids_stmt = (
            select(BackgroundJob.id)
            .where(
                BackgroundJob.status == JobStatus.COMPLETED,
                BackgroundJob.updated_at < cutoff,
            )
            .limit(batch_size)
        )
        job_ids = list((await self.session.execute(ids_stmt)).scalars().all())
        if not job_ids:
            return 0
        await self.session.execute(
            delete(BackgroundJob).where(BackgroundJob.id.in_(job_ids))
        )
        await self.session.flush()
        return len(job_ids)
