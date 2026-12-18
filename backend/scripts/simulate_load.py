"""Isolated end-to-end load & capacity simulation for LeadPilot.

Simulates incoming WhatsApp user traffic, webhook ingestion, PostgreSQL job queue
(`FOR UPDATE SKIP LOCKED` + per-sender advisory locks), multi-replica BackgroundWorkers,
AI concurrency semaphores, token usage/cost, and outbound reply latency against an
isolated temporary PostgreSQL database (`leadpilot_loadtest`) so it never touches
production/dev data or triggers real Meta/Gemini charges by default.

Usage:
    python scripts/simulate_load.py --preset dev --users 50 --messages 100
    python scripts/simulate_load.py --preset prod --users 200 --messages 500 --webhook-burst
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import math
import os
import random
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

# Ensure `backend/` is on sys.path when invoked from repo root or `backend/`
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv

load_dotenv(BACKEND_DIR / ".env")

import asyncpg
import httpx
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Disable noisy INFO logs during high-volume load tests unless overridden
os.environ.setdefault("LOG_LEVEL", "WARNING")

from app.core.config import settings
from app.core.database import Base, get_async_database_url
from app.core.exceptions import AIError
from app.jobs.types import JobType
from app.models import (  # noqa: F401 - register all SQLAlchemy models
    ai_agent,
    ai_run,
    audit_log,
    background_job,
    business_playbook,
    campaign,
    conversation,
    conversation_memory,
    copilot,
    knowledge,
    knowledge_source,
    lead,
    meeting,
    message,
    messaging,
    notification,
    organization,
    organization_secret,
    outbound_message,
    phase3,
    qualification,
    rbac,
    refresh_token,
    tag,
    user,
    webhook_event,
)
from app.models.ai_agent import AIAgent
from app.models.ai_run import AIRun, AIRunStatus
from app.models.background_job import BackgroundJob, JobStatus
from app.models.business_playbook import (
    BusinessPlaybook,
    BusinessPlaybookVersion,
    PlaybookVersionStatus,
)
from app.models.knowledge import KnowledgeCategory, KnowledgeEntry
from app.models.organization import ChannelProvider, Organization, WhatsAppChannel
from app.models.tag import Tag
from app.repositories.ai_run_repository import _estimate_model_cost
from app.repositories.job_repository import JobRepository
from app.schemas.ai import AIAnalysisResult
from app.services.ai.client import GeminiAIClient
from app.services.ai.providers import AIProviderRegistry
from app.services.whatsapp.client import WhatsAppClient
from app.workers.worker import BackgroundWorker


PRESETS: dict[str, dict[str, int]] = {
    "dev": {
        "workers": 1,
        "worker_concurrency": 5,
        "ai_concurrency": 10,
        "db_pool_size": 20,
        "db_max_overflow": 10,
        "api_workers": 1,
    },
    "prod": {
        "workers": 3,
        "worker_concurrency": 8,
        "ai_concurrency": 10,
        "db_pool_size": 10,
        "db_max_overflow": 5,
        "api_workers": 4,
    },
}

SAMPLE_MESSAGES = [
    "Hi, I want pricing details for your services please",
    "Namaste, mujhe website development chahiye, kitna cost hoga?",
    "Can you share your digital marketing packages and timeline?",
    "We need SEO and Meta ads management for our clinic",
    "Please connect me with a human agent, I want to discuss custom work",
    "Hello, do you build e-commerce websites with payment gateway?",
    "What is the monthly retainer for lead generation?",
    "Can we schedule a call tomorrow at 3 PM?",
]


@dataclass
class SimStats:
    enqueued_at: dict[str, float] = field(default_factory=dict)
    claimed_at: dict[str, float] = field(default_factory=dict)
    completed_at: dict[str, float] = field(default_factory=dict)
    failed_jobs: int = 0
    ai_calls: int = 0
    ai_errors_injected: int = 0
    wa_sends: int = 0
    webhook_latencies_ms: list[float] = field(default_factory=list)
    webhook_errors: int = 0


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(int(len(sorted_vals) * pct), len(sorted_vals) - 1)
    return sorted_vals[idx]


def _lognormal_seconds(mean_ms: float, sigma: float = 0.35) -> float:
    if mean_ms <= 0:
        return 0.0
    mu = math.log(mean_ms / 1000.0) - (sigma * sigma) / 2.0
    return max(0.01, random.lognormvariate(mu, sigma))


def _build_whatsapp_payload(user_idx: int, msg_idx: int, phone_number_id: str) -> dict[str, Any]:
    phone = f"9198{user_idx % 100000000:08d}"
    text_body = SAMPLE_MESSAGES[msg_idx % len(SAMPLE_MESSAGES)]
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "sim_waba_id",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550000000",
                                "phone_number_id": phone_number_id,
                            },
                            "contacts": [{"profile": {"name": f"Sim User {user_idx}"}, "wa_id": phone}],
                            "messages": [
                                {
                                    "from": phone,
                                    "id": f"wamid.sim.{msg_idx}.{uuid.uuid4().hex[:12]}",
                                    "timestamp": str(int(time.time())),
                                    "text": {"body": text_body},
                                    "type": "text",
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def _sign_payload(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def _prepare_isolated_db(base_db_url: str, sim_db_name: str) -> str:
    """Create a fresh isolated PostgreSQL database and initialize schema."""
    async_url = get_async_database_url(base_db_url)
    # Replace DB name in URL for admin connection and target connection
    base_prefix = async_url.rsplit("/", 1)[0]
    admin_pg_url = base_prefix.replace("postgresql+asyncpg://", "postgresql://", 1) + "/postgres"
    sim_async_url = f"{base_prefix}/{sim_db_name}"

    conn = await asyncpg.connect(admin_pg_url)
    try:
        # Terminate any leftover connections and recreate DB
        await conn.execute(
            """
            SELECT pg_terminate_backend(pid)
            FROM pg_stat_activity
            WHERE datname = $1 AND pid <> pg_backend_pid()
            """,
            sim_db_name,
        )
        await conn.execute(f'DROP DATABASE IF EXISTS "{sim_db_name}"')
        await conn.execute(f'CREATE DATABASE "{sim_db_name}"')
    finally:
        await conn.close()

    engine = create_async_engine(sim_async_url, echo=False)
    async with engine.begin() as db_conn:
        await db_conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    return sim_async_url


async def _drop_isolated_db(base_db_url: str, sim_db_name: str) -> None:
    async_url = get_async_database_url(base_db_url)
    base_prefix = async_url.rsplit("/", 1)[0]
    admin_pg_url = base_prefix.replace("postgresql+asyncpg://", "postgresql://", 1) + "/postgres"
    conn = await asyncpg.connect(admin_pg_url)
    try:
        await conn.execute(
            """
            SELECT pg_terminate_backend(pid)
            FROM pg_stat_activity
            WHERE datname = $1 AND pid <> pg_backend_pid()
            """,
            sim_db_name,
        )
        await conn.execute(f'DROP DATABASE IF EXISTS "{sim_db_name}"')
    finally:
        await conn.close()


async def _seed_simulation_org(
    session_factory: async_sessionmaker[AsyncSession],
    phone_number_id: str,
) -> uuid.UUID:
    """Seed an organization, WhatsApp channel, tags, knowledge, and v2 playbook."""
    async with session_factory() as session:
        org = Organization(
            name="LoadTest Agency",
            slug=f"loadtest-{uuid.uuid4().hex[:8]}",
        )
        session.add(org)
        await session.flush()

        channel = WhatsAppChannel(
            organization_id=org.id,
            provider=ChannelProvider.META_CLOUD,
            phone_number_id=phone_number_id,
            waba_id="sim_waba_id",
            access_token="mock_whatsapp_access_token",
            app_secret=settings.META_APP_SECRET,
            status="ACTIVE",
        )
        session.add(channel)

        for tag_name in ["Website Development", "Digital Marketing", "Pricing Inquiry", "Callback Requested"]:
            session.add(Tag(organization_id=org.id, name=tag_name))

        session.add(
            KnowledgeEntry(
                organization_id=org.id,
                title="Services & Pricing Overview",
                content="We offer Website Development starting at $1,500 and Digital Marketing retainers starting at $800/month.",
                category=KnowledgeCategory.PRICING,
                is_active=True,
            )
        )

        agent = AIAgent(
            organization_id=org.id,
            name="Sim Sales Agent",
        )
        session.add(agent)
        await session.flush()

        playbook = BusinessPlaybook(
            organization_id=org.id,
            ai_agent_id=agent.id,
        )
        session.add(playbook)
        await session.flush()

        pb_version = BusinessPlaybookVersion(
            playbook_id=playbook.id,
            version_number=1,
            status=PlaybookVersionStatus.PUBLISHED,
            company_profile={
                "business_name": "LoadTest Agency",
                "industry": "Digital Agency",
                "description": "Full-service web development and digital marketing agency.",
                "website": "https://example.com",
                "operating_hours": "Mon-Sat 10:00 AM - 7:00 PM",
                "locations": ["Mumbai"],
                "target_customers": "SMBs and Clinics",
            },
            services_and_pricing=[
                {"name": "Website Development", "price": "$1,500", "description": "Custom business website"},
                {"name": "Digital Marketing", "price": "$800/mo", "description": "Meta & Google Ads"},
            ],
        )
        session.add(pb_version)
        await session.flush()
        playbook.active_version_id = pb_version.id
        await session.commit()
        return org.id


def _install_simulation_patches(
    args: argparse.Namespace,
    stats: SimStats,
    worker_semaphores: dict[int, asyncio.Semaphore],
) -> None:
    """Patch outbound WhatsApp & (unless --live-ai) Gemini AI calls with realistic async simulation."""

    async def _sim_wa_send(
        self: WhatsAppClient,
        to_phone: str,
        body: str,
        reply_to_message_id: str | None = None,
    ) -> dict[str, Any]:
        stats.wa_sends += 1
        if args.wa_latency_ms > 0:
            await asyncio.sleep(_lognormal_seconds(args.wa_latency_ms, sigma=0.25))
        return {
            "messaging_product": "whatsapp",
            "contacts": [{"input": to_phone, "wa_id": to_phone}],
            "messages": [{"id": f"wamid.sim.out.{uuid.uuid4().hex[:12]}"}],
        }

    WhatsAppClient.send_text_message = _sim_wa_send  # type: ignore[method-assign]

    if args.live_ai:
        api_key = (args.api_key or os.environ.get("SIM_AI_API_KEY") or "").strip()
        if not api_key and args.provider == "gemini" and settings.GEMINI_API_KEY != "mock_gemini_api_key":
            api_key = settings.GEMINI_API_KEY
        if not api_key or api_key == "mock_gemini_api_key":
            raise ValueError(
                "--live-ai requires an API key via --api-key or SIM_AI_API_KEY environment variable."
            )
        live_provider = AIProviderRegistry.get(
            args.provider,
            api_key=api_key,
            model_name=args.model,
            base_url=args.base_url,
        )

        @classmethod  # type: ignore[misc]
        async def _sim_for_org(cls: type[GeminiAIClient], organization_id: Any, session: Any) -> GeminiAIClient:
            return cls(
                api_key=live_provider.api_key,
                model_name=live_provider.model_name,
                mock_mode=False,
                provider=live_provider,
                fallback_models=[],
            )

        GeminiAIClient.for_organization = _sim_for_org  # type: ignore[method-assign]

    if not args.live_ai:
        async def _sim_ai_call(
            self: GeminiAIClient,
            system_instruction: str,
            user_prompt: str,
            latest_message: str,
            allowed_tags: list[str],
            start_time: float,
        ) -> tuple[AIAnalysisResult, dict[str, Any]]:
            task = asyncio.current_task()
            worker_idx = getattr(task, "_sim_worker_idx", 0)
            sem = worker_semaphores.get(worker_idx)

            async def _do_call() -> tuple[AIAnalysisResult, dict[str, Any]]:
                stats.ai_calls += 1
                if args.ai_error_rate > 0 and random.random() < args.ai_error_rate:
                    stats.ai_errors_injected += 1
                    await asyncio.sleep(0.15)
                    raise AIError("Simulated 429 RESOURCE_EXHAUSTED from AI provider")

                delay = _lognormal_seconds(args.ai_latency_ms, sigma=0.35)
                await asyncio.sleep(delay)

                # Estimate realistic input tokens from compiled system prompt + context (~4 chars/token)
                approx_prompt_tokens = max(150, (len(system_instruction) + len(user_prompt)) // 4)
                input_tokens = max(
                    100,
                    int(random.gauss(max(args.input_tokens, approx_prompt_tokens), args.input_tokens * 0.12)),
                )
                output_tokens = max(30, int(random.gauss(args.output_tokens, args.output_tokens * 0.2)))

                result, _ = self._generate_mock_response(
                    latest_message=latest_message,
                    allowed_tags=allowed_tags,
                    start_time=start_time,
                )
                metrics = {
                    "model": self.model_name or settings.GEMINI_MODEL,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "latency": round(time.time() - start_time, 3),
                    "status": AIRunStatus.SUCCESS,
                }
                return result, metrics

            if sem is not None:
                async with sem:
                    return await _do_call()
            return await _do_call()

        GeminiAIClient._execute_gemini_call = _sim_ai_call  # type: ignore[method-assign]


class InstrumentedWorker(BackgroundWorker):
    """BackgroundWorker subclass that records claim/complete timestamps and tags worker_idx for AI semaphore."""

    def __init__(self, worker_idx: int, stats: SimStats, **kwargs: Any):
        super().__init__(**kwargs)
        self.worker_idx = worker_idx
        self.stats = stats

    async def _claim_next_job(self) -> tuple[Any, str, dict[str, Any]] | None:
        claimed = await super()._claim_next_job()
        if claimed:
            job_id, _, _ = claimed
            self.stats.claimed_at[str(job_id)] = time.perf_counter()
        return claimed

    async def _execute_job(self, job_id: Any, job_type: str, payload: dict[str, Any]) -> None:
        task = asyncio.current_task()
        if task is not None:
            setattr(task, "_sim_worker_idx", self.worker_idx)
        await super()._execute_job(job_id, job_type, payload)
        self.stats.completed_at[str(job_id)] = time.perf_counter()


async def _run_webhook_ingestion(
    args: argparse.Namespace,
    session_factory: async_sessionmaker[AsyncSession],
    phone_number_id: str,
    stats: SimStats,
) -> float:
    """Send signed webhook requests through FastAPI ASGI app into isolated DB."""
    from app.core import database as db_module
    from app.main import app

    async def _override_db():
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[db_module.get_db_session] = _override_db
    sem = asyncio.Semaphore(min(args.http_concurrency, max(1, args.messages)))

    transport = httpx.ASGITransport(app=app)
    t_start = time.perf_counter()
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://simtest") as client:
            async def _send(idx: int) -> None:
                user_idx = idx % args.users
                payload = _build_whatsapp_payload(user_idx, idx, phone_number_id)
                raw = json.dumps(payload).encode("utf-8")
                sig = _sign_payload(raw, settings.META_APP_SECRET)

                if args.arrival_rate > 0:
                    await asyncio.sleep(idx / args.arrival_rate)

                async with sem:
                    t0 = time.perf_counter()
                    try:
                        resp = await client.post(
                            "/webhooks/whatsapp",
                            content=raw,
                            headers={
                                "Content-Type": "application/json",
                                "X-Hub-Signature-256": sig,
                            },
                        )
                        if resp.status_code != 200:
                            stats.webhook_errors += 1
                    except Exception:
                        stats.webhook_errors += 1
                    finally:
                        stats.webhook_latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            await asyncio.gather(*(_send(i) for i in range(args.messages)))
    finally:
        app.dependency_overrides.clear()

    # Stamp enqueued_at for all created jobs
    async with session_factory() as session:
        rows = (await session.execute(select(BackgroundJob.id))).scalars().all()
        now_perf = time.perf_counter()
        for jid in rows:
            stats.enqueued_at[str(jid)] = t_start if args.arrival_rate <= 0 else now_perf

    return time.perf_counter() - t_start


async def _enqueue_jobs_directly(
    args: argparse.Namespace,
    session_factory: async_sessionmaker[AsyncSession],
    phone_number_id: str,
    stats: SimStats,
) -> float:
    """Enqueue WhatsApp message jobs into PostgreSQL (at arrival_rate or instant burst)."""
    t_start = time.perf_counter()

    async def _enqueue_one(idx: int) -> None:
        if args.arrival_rate > 0:
            await asyncio.sleep(idx / args.arrival_rate)
        user_idx = idx % args.users
        payload = _build_whatsapp_payload(user_idx, idx, phone_number_id)
        async with session_factory() as session:
            repo = JobRepository(session)
            job = await repo.enqueue(
                job_type=JobType.PROCESS_WHATSAPP_MESSAGE,
                payload={
                    "event_id": f"sim_evt_{idx}_{uuid.uuid4().hex[:8]}",
                    "payload": payload,
                },
            )
            stats.enqueued_at[str(job.id)] = time.perf_counter()
            await session.commit()

    # Batch slightly to avoid exhausting pool during instant burst enqueue
    sem = asyncio.Semaphore(min(25, args.db_pool_size + args.db_max_overflow))

    async def _bounded_enqueue(idx: int) -> None:
        async with sem:
            await _enqueue_one(idx)

    await asyncio.gather(*(_bounded_enqueue(i) for i in range(args.messages)))
    return time.perf_counter() - t_start


async def run_simulation(args: argparse.Namespace) -> None:
    sim_db_name = "leadpilot_loadtest"
    phone_number_id = "sim_phone_number_id"

    print(f"\nPreparing isolated PostgreSQL database '{sim_db_name}'...")
    sim_async_url = await _prepare_isolated_db(settings.DATABASE_URL, sim_db_name)

    engine = create_async_engine(
        sim_async_url,
        pool_size=args.db_pool_size,
        max_overflow=args.db_max_overflow,
        pool_timeout=30,
        pool_pre_ping=True,
        echo=False,
    )
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    stats = SimStats()
    worker_semaphores = {
        i: asyncio.Semaphore(args.ai_concurrency)
        for i in range(args.workers)
    }
    _install_simulation_patches(args, stats, worker_semaphores)

    try:
        await _seed_simulation_org(session_factory, phone_number_id)

        # 1. Ingestion phase
        if args.webhook_burst:
            ingest_sec = await _run_webhook_ingestion(args, session_factory, phone_number_id, stats)
        else:
            ingest_sec = await _enqueue_jobs_directly(args, session_factory, phone_number_id, stats)

        # 2. Worker processing phase
        workers = [
            InstrumentedWorker(
                worker_idx=i,
                stats=stats,
                worker_id=f"sim-worker-{i + 1}",
                poll_interval=0.1,
                max_concurrent_jobs=args.worker_concurrency,
                session_factory=session_factory,
            )
            for i in range(args.workers)
        ]

        worker_tasks = [asyncio.create_task(w.start()) for w in workers]
        drain_start = time.perf_counter()

        # Poll until all jobs are COMPLETED or DEAD_LETTER (or timeout)
        timeout_sec = max(60.0, args.messages * 2.0)
        while True:
            async with session_factory() as session:
                counts_rows = (
                    await session.execute(
                        select(BackgroundJob.status, func.count(BackgroundJob.id)).group_by(BackgroundJob.status)
                    )
                ).all()
                counts = {str(st.value if hasattr(st, "value") else st): int(cnt) for st, cnt in counts_rows}

            pending = counts.get("PENDING", 0)
            running = counts.get("RUNNING", 0)
            if pending == 0 and running == 0:
                break
            if time.perf_counter() - drain_start > timeout_sec:
                print(f"[WARNING] Simulation timed out after {timeout_sec:.0f}s with {pending} pending, {running} running.")
                break
            await asyncio.sleep(0.15)

        drain_sec = time.perf_counter() - drain_start
        for w in workers:
            w.stop()
        await asyncio.gather(*worker_tasks, return_exceptions=True)

        # 3. Collect DB telemetry
        async with session_factory() as session:
            job_counts_rows = (
                await session.execute(
                    select(BackgroundJob.status, func.count(BackgroundJob.id)).group_by(BackgroundJob.status)
                )
            ).all()
            job_counts = {str(st.value if hasattr(st, "value") else st): int(cnt) for st, cnt in job_counts_rows}

            ai_agg = (
                await session.execute(
                    select(
                        func.count(AIRun.id),
                        func.coalesce(func.sum(AIRun.input_token_count), 0),
                        func.coalesce(func.sum(AIRun.output_token_count), 0),
                        func.coalesce(func.sum(AIRun.estimated_cost), 0),
                        func.coalesce(func.avg(AIRun.latency), 0.0),
                    ).where(AIRun.status == AIRunStatus.SUCCESS)
                )
            ).one()

            ai_failed = (
                await session.execute(
                    select(func.count(AIRun.id)).where(AIRun.status == AIRunStatus.FAILED)
                )
            ).scalar_one()

        _print_report(args, stats, ingest_sec, drain_sec, job_counts, ai_agg, int(ai_failed or 0))
    finally:
        await engine.dispose()
        if not args.keep_db:
            await _drop_isolated_db(settings.DATABASE_URL, sim_db_name)


def _print_report(
    args: argparse.Namespace,
    stats: SimStats,
    ingest_sec: float,
    drain_sec: float,
    job_counts: dict[str, int],
    ai_agg: Any,
    ai_failed: int,
) -> None:
    completed_jobs = job_counts.get("COMPLETED", 0)
    dead_jobs = job_counts.get("DEAD_LETTER", 0)

    e2e_latencies_ms: list[float] = []
    queue_wait_ms: list[float] = []
    exec_ms: list[float] = []

    for jid, comp_t in stats.completed_at.items():
        enq_t = stats.enqueued_at.get(jid)
        clm_t = stats.claimed_at.get(jid)
        if enq_t is not None and comp_t >= enq_t:
            e2e_latencies_ms.append((comp_t - enq_t) * 1000.0)
        if enq_t is not None and clm_t is not None and clm_t >= enq_t:
            queue_wait_ms.append((clm_t - enq_t) * 1000.0)
        if clm_t is not None and comp_t >= clm_t:
            exec_ms.append((comp_t - clm_t) * 1000.0)

    e2e_latencies_ms.sort()
    queue_wait_ms.sort()
    exec_ms.sort()

    ai_success_count = int(ai_agg[0] or 0)
    total_in_tok = int(ai_agg[1] or 0)
    total_out_tok = int(ai_agg[2] or 0)
    total_tok = total_in_tok + total_out_tok
    total_cost_usd = Decimal(str(ai_agg[3] or "0"))
    avg_ai_sec = float(ai_agg[4] or 0.0)

    replies_per_sec = completed_jobs / max(drain_sec, 0.001)
    replies_per_min = replies_per_sec * 60.0
    replies_per_hour = replies_per_min * 60.0

    total_worker_slots = args.workers * args.worker_concurrency
    effective_ai_slots = min(total_worker_slots, args.workers * args.ai_concurrency)
    theoretical_max_rps = effective_ai_slots / max(avg_ai_sec, 0.05)

    avg_in = total_in_tok / max(ai_success_count, 1)
    avg_out = total_out_tok / max(ai_success_count, 1)
    tok_per_min = (total_tok / max(drain_sec, 0.001)) * 60.0
    cost_per_1k_usd = (total_cost_usd / max(ai_success_count, 1)) * Decimal(1000)
    usd_to_inr = Decimal("85.0")

    print("\n" + "=" * 72)
    print(f"LEADPILOT LOAD & CAPACITY SIMULATION REPORT (preset={args.preset})")
    print("=" * 72)
    print("\n[1] Deployment & Test Profile")
    print(f"  Workers x Concurrency  : {args.workers} x {args.worker_concurrency} = {total_worker_slots} concurrent job slots")
    print(f"  AI Concurrency Limit   : {args.ai_concurrency}/worker (effective max {effective_ai_slots} concurrent AI calls)")
    print(f"  DB Pool (per process)  : pool_size={args.db_pool_size}, max_overflow={args.db_max_overflow}")
    print(f"  Workload               : {args.messages} messages across {args.users} unique users")
    active_model = args.model or settings.GEMINI_MODEL
    print(f"  AI Mode                : {f'LIVE ({args.provider}:{active_model})' if args.live_ai else f'SIMULATED (mean={args.ai_latency_ms}ms, err={args.ai_error_rate*100:.1f}%)'}")

    if args.webhook_burst and stats.webhook_latencies_ms:
        wh_sorted = sorted(stats.webhook_latencies_ms)
        wh_rps = len(wh_sorted) / max(ingest_sec, 0.001)
        print("\n[2] Webhook Ingestion (POST /webhooks/whatsapp)")
        print(f"  Throughput             : {wh_rps:.1f} req/s ({len(wh_sorted)} requests in {ingest_sec:.2f}s)")
        print(f"  Errors                 : {stats.webhook_errors}")
        print(
            f"  HTTP Latency (ms)      : p50={_percentile(wh_sorted, 0.50):.1f} | "
            f"p95={_percentile(wh_sorted, 0.95):.1f} | p99={_percentile(wh_sorted, 0.99):.1f} | max={wh_sorted[-1]:.1f}"
        )

    print("\n[3] Worker Throughput & Reply Rate")
    print(f"  Jobs Completed / Dead  : {completed_jobs} completed / {dead_jobs} dead-letter")
    print(f"  Queue Drain Time       : {drain_sec:.2f}s")
    print(f"  Avg Reply Rate         : {replies_per_sec:.2f} replies/sec | {replies_per_min:.0f} replies/min | {replies_per_hour:,.0f} replies/hr")
    print(f"  Theoretical AI Ceiling : ~{theoretical_max_rps:.2f} replies/sec ({theoretical_max_rps*60:.0f}/min) at {avg_ai_sec*1000:.0f}ms avg AI latency")

    print("\n[4] Reply Latency Breakdown (ms)")
    if queue_wait_ms:
        print(
            f"  Queue Wait             : avg={statistics.mean(queue_wait_ms):.0f} | "
            f"p50={_percentile(queue_wait_ms, 0.50):.0f} | p95={_percentile(queue_wait_ms, 0.95):.0f} | max={queue_wait_ms[-1]:.0f}"
        )
    if exec_ms:
        print(
            f"  Worker Exec (DB+AI+WA) : avg={statistics.mean(exec_ms):.0f} | "
            f"p50={_percentile(exec_ms, 0.50):.0f} | p95={_percentile(exec_ms, 0.95):.0f} | max={exec_ms[-1]:.0f}"
        )
    if e2e_latencies_ms:
        print(
            f"  End-to-End (Enq->Sent) : avg={statistics.mean(e2e_latencies_ms):.0f} | "
            f"p50={_percentile(e2e_latencies_ms, 0.50):.0f} | p95={_percentile(e2e_latencies_ms, 0.95):.0f} | "
            f"p99={_percentile(e2e_latencies_ms, 0.99):.0f} | max={e2e_latencies_ms[-1]:.0f}"
        )

    print("\n[5] AI Usage, Tokens & Cost")
    print(f"  Model                  : {active_model}")
    print(f"  AI Runs                : {ai_success_count} success | {ai_failed} failed | {stats.ai_errors_injected} injected transient errors")
    print(f"  Avg AI Call Latency    : {avg_ai_sec * 1000:.0f} ms")
    print(f"  Input Tokens           : {total_in_tok:,} total (avg {avg_in:.0f}/reply)")
    print(f"  Output Tokens          : {total_out_tok:,} total (avg {avg_out:.0f}/reply)")
    print(f"  Total Tokens           : {total_tok:,} ({tok_per_min:,.0f} tokens/min)")
    print(f"  Estimated Run Cost     : ${total_cost_usd:.5f} USD (INR {total_cost_usd * usd_to_inr:.2f})")
    print(f"  Projected Cost / 1k    : ${cost_per_1k_usd:.4f} USD (INR {cost_per_1k_usd * usd_to_inr:.2f})")
    print(f"  Projected Cost / 100k  : ${cost_per_1k_usd * 100:.2f} USD (INR {cost_per_1k_usd * 100 * usd_to_inr:,.0f})")

    # Bottleneck & user capacity estimation
    # Assume an active WhatsApp lead sends ~1 message every 60s during an active chat session
    sustainable_active_users_1msg_min = int(replies_per_min)
    sustainable_active_users_2msg_min = int(replies_per_min / 2)
    print("\n[6] Capacity & Bottleneck Analysis")
    print(f"  Sustainable Active Users (1 msg/min each) : ~{sustainable_active_users_1msg_min:,} concurrent users")
    print(f"  Sustainable Active Users (2 msg/min each) : ~{sustainable_active_users_2msg_min:,} concurrent users")
    if args.worker_concurrency < args.ai_concurrency:
        print("  Primary Bottleneck     : WORKER_MAX_CONCURRENT_JOBS (worker slots saturate before AI semaphore)")
    elif effective_ai_slots < total_worker_slots:
        print("  Primary Bottleneck     : GEMINI_MAX_CONCURRENT_CALLS (AI semaphore limits concurrency)")
    else:
        print("  Primary Bottleneck     : AI provider latency & worker slot count (balanced)")
    print("=" * 72 + "\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LeadPilot isolated load & capacity simulator")
    parser.add_argument("--preset", choices=["dev", "prod", "custom"], default="dev")
    parser.add_argument("--users", type=int, default=50, help="Number of unique simulated WhatsApp leads")
    parser.add_argument("--messages", type=int, default=100, help="Total incoming messages to simulate")
    parser.add_argument("--arrival-rate", type=float, default=0.0, help="Messages/sec arrival rate (0 = instant burst)")
    parser.add_argument("--workers", type=int, default=None, help="Override worker replica count")
    parser.add_argument("--worker-concurrency", type=int, default=None, help="Override WORKER_MAX_CONCURRENT_JOBS")
    parser.add_argument("--ai-concurrency", type=int, default=None, help="Override GEMINI_MAX_CONCURRENT_CALLS")
    parser.add_argument("--db-pool-size", type=int, default=None, help="Override SQLAlchemy pool_size")
    parser.add_argument("--db-max-overflow", type=int, default=None, help="Override SQLAlchemy max_overflow")
    parser.add_argument("--ai-latency-ms", type=float, default=1200.0, help="Simulated mean AI latency in ms")
    parser.add_argument("--ai-error-rate", type=float, default=0.0, help="Simulated transient AI error rate (0.0 - 1.0)")
    parser.add_argument("--wa-latency-ms", type=float, default=120.0, help="Simulated Meta WhatsApp API latency in ms")
    parser.add_argument("--input-tokens", type=int, default=850, help="Simulated mean input tokens per AI call")
    parser.add_argument("--output-tokens", type=int, default=110, help="Simulated mean output tokens per AI call")
    parser.add_argument("--webhook-burst", action="store_true", help="Also benchmark FastAPI /webhooks/whatsapp ingestion")
    parser.add_argument("--http-concurrency", type=int, default=50, help="Concurrent HTTP requests for --webhook-burst")
    parser.add_argument("--live-ai", action="store_true", help="Use real AI provider instead of simulated AI latency")
    parser.add_argument("--provider", default="gemini", help="AI provider for --live-ai (gemini, openai, anthropic, openai_compatible)")
    parser.add_argument("--model", default=None, help="Model name override for --live-ai")
    parser.add_argument("--base-url", default=None, help="Base URL override for openai_compatible")
    parser.add_argument("--api-key", default=None, help="API key for --live-ai (or set SIM_AI_API_KEY env var)")
    parser.add_argument("--keep-db", action="store_true", help="Keep leadpilot_loadtest DB after run for inspection")

    args = parser.parse_args()
    base = PRESETS.get(args.preset, PRESETS["dev"])
    for key in ("workers", "worker_concurrency", "ai_concurrency", "db_pool_size", "db_max_overflow"):
        if getattr(args, key) is None:
            setattr(args, key, base[key])
    return args


if __name__ == "__main__":
    cli_args = parse_args()
    asyncio.run(run_simulation(cli_args))
