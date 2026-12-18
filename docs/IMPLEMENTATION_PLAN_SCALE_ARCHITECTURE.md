# Implementation Plan: Production Scale Architecture (1k–10k Lead Requests)

## 1. Goal & Target Workload

Design the live production architecture and exact codebase changes so LeadFlow AI handles **1,000 to 10,000 incoming lead messages** (bursts from Meta CTWA ads, Lead Ads, or broadcasts) without dropping webhooks, timing out, exhausting PostgreSQL connections, or hitting cascading Gemini/Meta rate-limit failures.

### Throughput Math (AI Reply Pipeline)
Each inbound message triggers ~1–2s of I/O (DB + Gemini `generate_content` + Meta Graph API send).

| Burst Size | Target Drain Time | Required Throughput | How to Achieve It |
|---|---|---|---|
| **1,000 leads** | < 1–2 min | ~10–17 msg/s | 2–3 worker replicas × `WORKER_MAX_CONCURRENT_JOBS=8–10` |
| **10,000 leads** | < 5–10 min | ~17–35 msg/s | 4–6 worker replicas × `WORKER_MAX_CONCURRENT_JOBS=10` (40–60 in-flight jobs total) + PgBouncer |

---

## 2. Current Baseline & Bottlenecks (Observed in Code)

The foundation is already **webhook-decoupled and durable**:
- `POST /webhooks/whatsapp` (`app/api/webhooks/whatsapp.py`) and `POST /webhooks/instagram` (`app/api/webhooks/instagram.py`) verify HMAC signatures, deduplicate in `webhook_events`, enqueue into `background_jobs`, and return `200 OK` without waiting for AI.
- `JobRepository.claim_job()` (`app/repositories/job_repository.py`) uses `FOR UPDATE SKIP LOCKED` on PostgreSQL.
- `GeminiAIClient` (`app/services/ai/client.py`) has a 20s `asyncio.wait_for` timeout, model fallback (`GEMINI_MODEL` → `GEMINI_FALLBACK_MODEL`), and dead-letter protection on final worker retry.

However, **five bottlenecks** will break or stall a 1k–10k burst today:

1. **Sequential Worker Loop (`app/workers/worker.py`)**
   - `config.py` defines `WORKER_MAX_CONCURRENT_JOBS = 5`, **but `BackgroundWorker.start()` awaits one `_process_next_job()` at a time**.
   - 1 worker = ~30 msg/min (~33 min for 1k leads, ~5.5 hours for 10k leads).
2. **No Gemini Concurrency / Rate-Limit Guard (`app/services/ai/client.py`)**
   - All orgs share one `settings.GEMINI_API_KEY`. Firing 40+ concurrent requests without a semaphore or rate limiter triggers `429`/`503` storms, and the fixed `0.6s` sleep causes synchronized retry collisions.
3. **Database Connection Pool Exhaustion (`app/core/database.py`, `docker-compose.yml`)**
   - Each Python process opens `DATABASE_POOL_SIZE=20` + `max_overflow=10` (30 connections). Scaling to 6 worker replicas + 4 API Uvicorn workers = up to 300 connections, exceeding default PostgreSQL `max_connections` (100).
4. **Queue Table Bloat & Missing Composite Index (`app/models/background_job.py`)**
   - `background_jobs` has single-column indexes (`status`, `next_run_time`, `conversation_id`), not a composite partial index for `claim_job()`. Completed rows are never pruned, slowing claims as the table grows.
5. **No Per-Org Fairness / Burst Protection (`app/jobs/handlers.py`)**
   - One org receiving a 5,000-message spike can monopolize worker slots and Gemini RPM/TPM quota, starving other paying clients.
   - Webhooks enqueue without `conversation_id` (since the lead/conv is created inside the worker), allowing two rapid messages from the same phone to race.

---

## 3. Live Production Architecture

```text
                    Meta (WhatsApp / Instagram)
                                │
                                ▼
                   Reverse Proxy / Load Balancer
                  (TLS, rate-limit, request IDs)
                                │
                                ▼
              ┌───────────────────────────────────┐
              │  FastAPI API Service (2–4 Uvicorn │
              │  workers, stateless, no AI calls) │
              └─────────────────┬─────────────────┘
                                │
                                ▼
              ┌───────────────────────────────────┐
              │       PgBouncer (Transaction      │
              │    pooling, 200+ client conns →   │
              │      40–60 real PG conns)         │
              └─────────────────┬─────────────────┘
                                │
                                ▼
              ┌───────────────────────────────────┐
              │   PostgreSQL 17 (Primary + Daily  │
              │    off-server backups to S3/R2)   │
              └─────────────────▲─────────────────┘
                                │ FOR UPDATE SKIP LOCKED
                                │
     ┌──────────────────────────┴──────────────────────────┐
     │     Worker Replicas (2–6 containers)                │
     │  Each runs N concurrent asyncio tasks               │
     │  (WORKER_MAX_CONCURRENT_JOBS=8..10)                 │
     │  • Inbound AI replies + Meta Graph sends            │
     │  • Bounded Gemini semaphore + jittered backoff      │
     │  • 1 dedicated leader/tick or advisory lock for     │
     │    scheduler_tick() (broadcasts/automations/cleanup)│
     └──────────────┬───────────────────────────┬──────────┘
                    │                           │
                    ▼                           ▼
           Google Gemini API             Meta Graph API
      (Primary + Fallback models)    (WhatsApp / Instagram)
```

### Why keep PostgreSQL as the queue for 1k–10k (instead of adding Redis/Celery now)?
- `FOR UPDATE SKIP LOCKED` handles **hundreds of jobs/sec** cleanly once indexed and pruned.
- Zero new infrastructure to operate until you exceed ~50k+ jobs/minute or need sub-10ms pub/sub.
- Atomic transactional enqueueing (deduped `webhook_events` + `background_jobs` in one commit) prevents lost messages.

---

## 4. Code Changes (Module-by-Module Implementation Plan)

Build one module at a time; each module is complete and testable on its own.

### Module S1 — Concurrent Worker Execution & Graceful Shutdown
**Files:** `backend/app/workers/worker.py`, `backend/app/core/config.py`, `backend/scripts/run_worker.py`

1. **Bounded Async Task Pool in `BackgroundWorker`:**
   - Track in-flight tasks in `self._active_tasks: set[asyncio.Task]` bounded by `settings.WORKER_MAX_CONCURRENT_JOBS`.
   - In `start()`, while `len(self._active_tasks) < max_concurrent` and `self._running`, claim a job and spawn `asyncio.create_task(self._execute_claimed_job(job))`.
   - Only sleep `self.poll_interval` when no job was available (empty queue) or all slots are full (wait `asyncio.FIRST_COMPLETED` on `_active_tasks` with `poll_interval` timeout).
2. **Separate `claim_job` from execution:**
   - Keep `claim_job()` fast (short transaction, commit immediately) so DB row locks are held for milliseconds, not for the 20s AI call.
   - Move `scheduler_tick()` to run on its own timer/task, protected by a PostgreSQL advisory lock (`pg_try_advisory_lock`) so 6 worker replicas don't run `scheduler_tick()` 6 times every 30s.
3. **Graceful Shutdown:**
   - On `SIGINT`/`SIGTERM`, stop claiming new jobs and `await asyncio.gather(*self._active_tasks, return_exceptions=True)` (with a shutdown timeout) so in-flight AI replies finish cleanly.

**Done when:** 1 worker with `WORKER_MAX_CONCURRENT_JOBS=5` processes 10 mocked 1s AI jobs in ~2–3s instead of ~10s, and shuts down without orphan `RUNNING` jobs.

---

### Module S2 — Gemini Concurrency Guard, Jitter & Circuit Protection
**Files:** `backend/app/services/ai/client.py`, `backend/app/core/config.py`

1. **Config knobs (`config.py`):**
   - `GEMINI_MAX_CONCURRENT_CALLS: int = 10` (per worker process; `0` = unlimited).
   - `GEMINI_REQUEST_TIMEOUT_SECONDS: float = 20.0` (replace hardcoded `20.0`).
2. **Process-wide `asyncio.Semaphore` (`client.py`):**
   - Gate `client.aio.models.generate_content(...)` with a lazy per-event-loop `asyncio.Semaphore(settings.GEMINI_MAX_CONCURRENT_CALLS)` so bursts queue cleanly in memory instead of triggering `429` storms.
3. **Jittered Exponential Backoff (`client.py`):**
   - Replace fixed `await asyncio.sleep(0.6)` with `base * (2 ** idx) + random.uniform(0.1, 0.5)` so concurrent failed calls spread out.
4. **Outbound Meta `httpx` Connection Reuse:**
   - Verify `WhatsAppClient` / `InstagramClient` reuse a shared `httpx.AsyncClient` (connection pooling + HTTP keep-alive) rather than opening a new TLS connection per outbound message.

**Done when:** Unit tests verify concurrency is capped at `GEMINI_MAX_CONCURRENT_CALLS`, retries use jittered backoff, and timeouts use config.

---

### Module S3 — Queue Indexing, Pruning & Same-Sender Race Protection
**Files:** `backend/app/models/background_job.py`, new Alembic migration, `backend/app/repositories/job_repository.py`, `backend/app/jobs/phase3.py`, `backend/app/jobs/handlers.py`

1. **Composite Partial Index on `background_jobs`:**
   - Add migration creating index on `(next_run_time)` `WHERE status IN ('PENDING', 'RUNNING')` (PostgreSQL) so `claim_job()` stays O(log active_jobs) even with millions of historical rows.
2. **Completed Job Retention Cleanup:**
   - Add `JobRepository.prune_completed_jobs(older_than_days=7, batch_size=1000)` and call it periodically inside `scheduler_tick()` (e.g., once per hour).
3. **Same-Sender Serialization:**
   - When `handle_whatsapp_message_job` / `handle_instagram_message_job` resolves `(resolved_org_id, from_phone)` or `conv.id`, acquire a transaction-scoped `pg_advisory_xact_lock(hashtext(f"{org_id}:{from_phone}"))` (on PostgreSQL) before creating/reading the lead & conversation, or update `job.conversation_id` when claimed/created. This prevents duplicate lead/reply races if a user sends 2 messages 500ms apart.

**Done when:** Migration applies cleanly, `prune_completed_jobs` deletes old completed rows in batches, and concurrent webhooks for the same phone number serialize cleanly.

---

### Module S4 — Per-Org Fairness & AI Budget Guard (Links to Plan A2/A3)
**Files:** `backend/app/jobs/handlers.py`, `backend/app/repositories/ai_run_repository.py`, `backend/app/core/config.py`

1. **Per-Org Daily AI Cap:**
   - Before calling `GeminiAIClient`, check the org's daily `ai_runs` count / token usage (or `usage_counters` from Plan A2).
   - If exceeded, skip the AI call, save the inbound message, and route to human (`HUMAN_ACTIVE` or notify owner) instead of letting one client exhaust the shared Gemini key.
2. **Queue Depth & Lag Metrics:**
   - Update `GET /health` (or add `GET /health/queue`) to report `pending_jobs`, `oldest_pending_age_seconds`, and `dead_letter_jobs` for uptime/alerting (Plan A4).

---

### Module S5 — Production Deployment & Load Verification
**Files:** `docker-compose.prod.yml` (new), `backend/app/core/database.py`, load-test script in `backend/scripts/`

1. **Production `docker-compose.prod.yml`:**
   - **API:** `uvicorn app.main:app --workers 4` (no `--reload`, no volume mount over `/app`, `seed_data.py` removed from startup).
   - **PgBouncer:** sits in front of `postgres` in `transaction` pool mode (`max_client_conn = 300`, `default_pool_size = 40`).
   - **Worker:** `deploy.replicas: 3` (scalable with `docker compose up -d --scale worker=5`), smaller per-process SQLAlchemy pool (`DATABASE_POOL_SIZE=10`, `DATABASE_MAX_OVERFLOW=5`) since PgBouncer handles pooling.
   - **Worker Healthcheck:** replace `healthcheck: disable: true` with a heartbeat file or DB heartbeat check.
2. **Load Test Verification (1k & 10k simulation):**
   - Run a load script posting 1,000 and 10,000 signed mock WhatsApp webhooks against `/webhooks/whatsapp` with `GEMINI_API_KEY=mock_gemini_api_key` and `MESSAGING_PROVIDER=mock`.
   - Measure: webhook p95 latency (< 100ms), 0 dropped events, 0 duplicate replies, queue drain time, and DB connection count.

---

### Module S6 — Per-Org API Keys & Secrets Configuration (BYOK + Encrypted Storage)
**Why:** Today, `GeminiAIClient` uses one global `settings.GEMINI_API_KEY`, and `automation_settings` only stores behavioral JSON (no secrets). Letting each workspace configure and test its own API keys isolates rate limits across clients (BYOK) and gives admins a proper UI instead of editing `.env` files.

**Files:** `backend/app/core/security.py` (or `crypto.py`), new `org_secrets` model + Alembic migration, `backend/app/api/v1/settings.py` (or `integrations.py`), `backend/app/services/ai/client.py`, `backend/app/jobs/handlers.py`, `frontend/src/app/dashboard/settings/`

1. **Encrypted Storage at Rest:**
   - Table `organization_secrets` (`organization_id`, `provider` e.g. `gemini` / `whatsapp` / `instagram` / `resend`, `encrypted_payload`, `key_hint` e.g. `••••a1b2`, `is_active`, `last_verified_at`).
   - Encrypt with `cryptography.fernet.Fernet` using `settings.SECRETS_ENCRYPTION_KEY` (never store or log plaintext keys; never return full keys in `GET` responses—only `configured: bool`, `key_hint`, and `last_verified_at`).
2. **Runtime Resolution & Rate-Limit Isolation:**
   - `GeminiAIClient.for_organization(org_id, session)`: loads the org's decrypted Gemini key if configured, otherwise falls back to `settings.GEMINI_API_KEY`.
   - Key the `asyncio.Semaphore` in Module S2 **per API key hash** (not just globally), so an org using its own Gemini key gets its own independent concurrency/RPM lane and isn't throttled by another org's 10k burst.
   - Apply the same pattern for `WhatsAppChannel` / `InstagramChannel` tokens (encrypting stored `access_token` / `app_secret`).
3. **Admin API & Settings UI:**
   - `GET /api/v1/settings/api-keys` (masked status), `PUT /api/v1/settings/api-keys/{provider}` (validate & save), `DELETE /api/v1/settings/api-keys/{provider}` (revert to platform default), `POST /api/v1/settings/api-keys/{provider}/test` (live lightweight check against Gemini/Meta before saving).
   - Frontend Settings → **API Keys & Integrations** tab: masked inputs, "Test Connection" button, status badge (`Verified` / `Using Platform Key` / `Invalid`), and clear permission check (Admin/Owner only).

**Done when:** An admin can save, test, mask-view, and delete their org's Gemini API key from the UI, the worker uses that org's key with an isolated semaphore, and plaintext keys never appear in API responses or logs.

---

## 5. Recommended Execution Order

1. **Module S1** (Concurrent Worker) — immediate 5×–10× throughput gain.
2. **Module S2** (Gemini Semaphore + Jitter + `httpx` reuse) — prevents `429` cascades.
3. **Module S3** (Index + Pruning + Advisory Lock) — keeps Postgres fast under 10k+ jobs.
4. **Module S6** (Per-Org Encrypted API Keys / BYOK) — isolates client quotas & gives admins proper key config UI.
5. **Module S5** (PgBouncer + Prod Compose + 1k/10k Load Test) — proves the system holds under load.
6. **Module S4** (Per-Org AI Cap + Queue Health) — pairs naturally with Plan A2/A3/A4.
