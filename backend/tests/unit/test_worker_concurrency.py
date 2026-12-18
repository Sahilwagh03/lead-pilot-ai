"""Unit tests for BackgroundWorker bounded concurrency and graceful shutdown."""

import asyncio
import time
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.workers.worker import BackgroundWorker


def _make_fake_session_factory():
    @asynccontextmanager
    async def _factory():
        session = SimpleNamespace(
            commit=AsyncMock(),
            rollback=AsyncMock(),
        )
        yield session

    return _factory


@pytest.mark.asyncio
async def test_worker_executes_jobs_concurrently():
    """4 jobs sleeping 0.2s each with max_concurrent_jobs=4 should finish well under 0.6s."""
    jobs = [
        SimpleNamespace(
            id=uuid.uuid4(),
            job_type="PROCESS_WHATSAPP_MESSAGE",
            payload={"idx": i},
            attempts=1,
            max_attempts=5,
        )
        for i in range(4)
    ]
    completed_ids: list[uuid.UUID] = []

    class FakeJobRepo:
        def __init__(self, _session):
            pass

        async def claim_job(self, **_kwargs):
            return jobs.pop(0) if jobs else None

        async def complete_job(self, job_id):
            completed_ids.append(job_id)

        async def fail_job(self, *_args, **_kwargs):
            raise AssertionError("No job should fail in this test")

    worker = BackgroundWorker(
        worker_id="test-concurrent",
        poll_interval=0.05,
        max_concurrent_jobs=4,
        session_factory=_make_fake_session_factory(),
    )

    async def slow_dispatch(_session, _job_type, _payload):
        await asyncio.sleep(0.2)
        if len(completed_ids) + 1 >= 4:
            worker.stop()

    with (
        patch("app.workers.worker.JobRepository", FakeJobRepo),
        patch("app.workers.worker.scheduler_tick", new=AsyncMock()),
        patch.object(worker, "_dispatch_job", side_effect=slow_dispatch),
    ):
        started = time.perf_counter()
        await worker.start()
        elapsed = time.perf_counter() - started

    assert len(completed_ids) == 4
    assert elapsed < 0.6


@pytest.mark.asyncio
async def test_worker_stop_drains_inflight_jobs():
    """Calling stop() while a job is running waits for it to finish before exiting."""
    job = SimpleNamespace(
        id=uuid.uuid4(),
        job_type="PROCESS_WHATSAPP_MESSAGE",
        payload={},
        attempts=1,
        max_attempts=5,
    )
    claimed_once = False
    finished = False
    completed_ids: list[uuid.UUID] = []

    class FakeJobRepo:
        def __init__(self, _session):
            pass

        async def claim_job(self, **_kwargs):
            nonlocal claimed_once
            if not claimed_once:
                claimed_once = True
                return job
            return None

        async def complete_job(self, job_id):
            completed_ids.append(job_id)

        async def fail_job(self, *_args, **_kwargs):
            pass

    worker = BackgroundWorker(
        worker_id="test-drain",
        poll_interval=0.02,
        max_concurrent_jobs=2,
        shutdown_timeout=5.0,
        session_factory=_make_fake_session_factory(),
    )

    async def slow_dispatch(_session, _job_type, _payload):
        nonlocal finished
        worker.stop()
        await asyncio.sleep(0.15)
        finished = True

    with (
        patch("app.workers.worker.JobRepository", FakeJobRepo),
        patch("app.workers.worker.scheduler_tick", new=AsyncMock()),
        patch.object(worker, "_dispatch_job", side_effect=slow_dispatch),
    ):
        await worker.start()

    assert finished is True
    assert completed_ids == [job.id]


@pytest.mark.asyncio
async def test_prune_completed_jobs_removes_only_old_completed(db_session):
    from datetime import timedelta

    from sqlalchemy import select

    from app.models.background_job import BackgroundJob, JobStatus
    from app.models.base import utc_now
    from app.repositories.job_repository import JobRepository

    now = utc_now()
    old_completed = BackgroundJob(
        job_type="PROCESS_WHATSAPP_MESSAGE",
        payload={},
        status=JobStatus.COMPLETED,
        updated_at=now - timedelta(days=10),
    )
    recent_completed = BackgroundJob(
        job_type="PROCESS_WHATSAPP_MESSAGE",
        payload={},
        status=JobStatus.COMPLETED,
        updated_at=now - timedelta(days=1),
    )
    old_pending = BackgroundJob(
        job_type="PROCESS_WHATSAPP_MESSAGE",
        payload={},
        status=JobStatus.PENDING,
        updated_at=now - timedelta(days=10),
    )
    db_session.add_all([old_completed, recent_completed, old_pending])
    await db_session.commit()

    repo = JobRepository(db_session)
    deleted = await repo.prune_completed_jobs(older_than_days=7, batch_size=100)
    await db_session.commit()

    assert deleted == 1
    remaining = list((await db_session.execute(select(BackgroundJob.id))).scalars().all())
    assert old_completed.id not in remaining
    assert recent_completed.id in remaining
    assert old_pending.id in remaining
