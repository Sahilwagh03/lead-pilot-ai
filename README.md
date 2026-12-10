# LeadFlow AI — Production-Ready WhatsApp AI Lead Management Backend

A high-performance, modular backend built with **FastAPI**, **Meta WhatsApp Cloud API**, **SQLAlchemy 2.0 (Async)**, **PostgreSQL 17**, **Google Gemini GenAI**, and **Pydantic v2**.

Designed for digital marketing agencies running Meta Click-to-WhatsApp advertising campaigns to automatically qualify leads, answer customer questions in English/Hindi/Hinglish, compute deterministic lead scores, assign approved tags, and provide a comprehensive REST API for custom Next.js CRM dashboards.

---

## 1. System Architecture

```text
Meta Click-to-WhatsApp Ad / Organic Inquiry
                 │
                 ▼
Meta WhatsApp Cloud API / Instagram Messaging
                 │  (HTTP POST JSON Webhook)
                 ▼
FastAPI Webhook Service (/webhooks/whatsapp, /webhooks/instagram)
   ├─ X-Hub-Signature-256 Validation (META_APP_SECRET)
   ├─ Event Deduplication (webhook_events table)
   ├─ Lead & Conversation Upsert
   ├─ Message Persistence (messages table)
   └─ Fast 200 OK Return (<200ms)
                 │
                 ▼ (Durable Enqueue)
PostgreSQL Background Job Queue (background_jobs table)
                 │
                 ▼ (FOR UPDATE SKIP LOCKED)
Asynchronous Background Worker (scripts/run_worker.py)
   ├─ Mode Check (Aborts if HUMAN_ACTIVE or AI_PAUSED)
   ├─ 24h Customer Service Window Check
   ├─ Context Assembly (Last 20 messages + Lead State)
   ├─ Knowledge Retrieval (PostgreSQL knowledge_entries)
   ├─ Gemini 2.5 Flash Generation & Classification
   ├─ Progressive Qualification & Deterministic Scoring
   ├─ Tag Assignment (Approved Allowlist)
   ├─ Pre-Dispatch Race-Condition Guard
   └─ Outbound Dispatch via MetaWhatsAppProvider
                 │
                 ▼
Meta Graph API (Outbound WhatsApp Reply)
                 │
                 ▼
Meta Status Webhooks (/webhooks/whatsapp)
   └─ Idempotent Status Updates (sent -> delivered -> read)
```

---

## 2. Key Architectural Features

### 1. WhatsApp Provider Abstraction (`WhatsAppProvider`)
Business logic and conversation workflows are decoupled from provider SDKs using a clean Python `Protocol`:
- `MetaWhatsAppProvider`: Production implementation using the Meta WhatsApp Cloud API (per-org credentials in `whatsapp_channels`).
- `MockWhatsAppProvider`: Deterministic in-memory provider for automated tests and local development.

### 2. Robust Webhook Security & Idempotency
- **Meta Signature Validation**: Authenticates `X-Hub-Signature-256` with the app secret.
- **Deduplication**: Inbound message ids are registered in `webhook_events`. Duplicates return 200 immediately without reprocessing.

### 3. Progressive Qualification & Deterministic Scoring
- Collects service interest, budget, timeline, location, and callback preference progressively.
- Scoring rules:
  - Service identified: **+15**
  - Budget provided: **+20**
  - Timeline provided: **+15**
  - Requirement within 30 days: **+20**
  - Callback requested: **+20**
  - Explicit buying intent: **+10**
- Temperature Mapping: **HOT** (70–100), **WARM** (40–69), **COLD** (0–39).

### 4. Race-Condition-Proof Human Handoff
- Supports 3 conversation modes: `AI_ACTIVE`, `HUMAN_ACTIVE`, `AI_PAUSED`.
- When an agent takes over or replies manually from the dashboard, mode switches to `HUMAN_ACTIVE`.
- The worker re-checks conversation mode **immediately prior to outbound dispatch** within a fresh database transaction, aborting automated sends if a human took control during Gemini inference.

### 5. WhatsApp Messaging Policy Compliance
- Enforces rolling **24-hour Customer Service Window**.
- Disallows free-form text messages outside permitted windows.
- Supports approved Meta message templates for authorized re-engagement.

---

## 3. Directory Structure

```text
leadflow-ai/
└── backend/
    ├── app/
    │   ├── main.py                     # FastAPI application entrypoint
    │   ├── api/
    │   │   ├── v1/                     # Dashboard REST APIs
    │   │   │   ├── auth.py             # Login, refresh, profile
    │   │   │   ├── leads.py            # Lead CRM, tags, timeline
    │   │   │   ├── conversations.py    # Shared inbox, pause/resume, assign
    │   │   │   ├── tags.py             # Tag catalog management
    │   │   │   ├── agents.py           # Team user accounts & roles
    │   │   │   ├── dashboard.py        # Analytics & conversion KPIs
    │   │   │   ├── knowledge.py        # Business ground truth knowledge
    │   │   │   ├── campaigns.py        # Attribution tracking
    │   │   │   └── settings.py         # Automation settings
    │   │   └── webhooks/
    │   │       ├── whatsapp.py         # Meta WhatsApp Cloud API webhooks
    │   │       └── instagram.py        # Instagram messaging webhooks
    │   ├── core/
    │   │   ├── config.py               # Pydantic environment settings
    │   │   ├── database.py             # Async SQLAlchemy engine & session
    │   │   ├── security.py             # Argon2 password hashing & JWT
    │   │   └── logging.py              # Structured logging
    │   ├── models/                     # SQLAlchemy ORM models
    │   ├── repositories/               # Data access layer
    │   ├── services/
    │   │   ├── ai/                     # Gemini AI conversation engine
    │   │   ├── whatsapp/               # Provider protocol & abstractions
    │   │   ├── qualification/          # Scoring & tagging orchestrator
    │   │   └── conversations/          # Human takeover & inbox service
    │   └── workers/
    │       └── worker.py               # PostgreSQL job worker process
    ├── alembic/                        # Database migrations
    ├── tests/                          # Pytest unit & integration test suite
    ├── Dockerfile                      # Production container image
    ├── docker-compose.yml              # Local orchestration (PostgreSQL + API + Worker)
    └── pyproject.toml                  # Project dependencies & tool configs
```

---

## 4. Quickstart & Local Setup

### Prerequisites
- Python 3.12+ (or 3.13)
- Docker & Docker Compose
- Meta developer app with WhatsApp Cloud API access
- Google Gemini API Key

### 1. Configure Environment
Copy `.env.example` to `.env` in `backend/`:
```bash
cp backend/.env.example backend/.env
```

Key environment variables:
```env
MESSAGING_PROVIDER=meta
WHATSAPP_ACCESS_TOKEN=your_whatsapp_access_token
WHATSAPP_PHONE_NUMBER_ID=your_phone_number_id
WHATSAPP_VERIFY_TOKEN=your_verify_token
META_APP_SECRET=your_meta_app_secret

GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
AI_ENABLED=true
```

### 2. Run with Docker Compose
```bash
docker compose up -d
```
This boots:
1. `postgres`: PostgreSQL 17 database on port `5432`.
2. `api`: FastAPI application on port `8000` (auto-runs migrations).
3. `worker`: Background asynchronous worker process.

### 3. Run Locally without Docker
```bash
# In terminal 1 (API Server):
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# In terminal 2 (Background Worker):
cd backend
python scripts/run_worker.py
```

---

## 5. Webhook Endpoints

| Webhook | Path | Purpose |
| :--- | :--- | :--- |
| **WhatsApp Verification** | `GET /webhooks/whatsapp` | Meta webhook verify-token handshake |
| **WhatsApp Inbound & Status** | `POST /webhooks/whatsapp` | Receives customer messages and delivery receipts, queues AI reply |
| **Instagram Verification** | `GET /webhooks/instagram` | Meta webhook verify-token handshake |
| **Instagram Inbound** | `POST /webhooks/instagram` | Receives Instagram DMs, queues AI reply |

---

## 6. Running Automated Tests

Run the complete test suite:
```bash
pytest
```

**Test Suite Coverage:**
- **Meta Integration**: Inbound webhook processing, signature validation, duplicate prevention, delivery status handling.
- **Worker & Pipeline**: End-to-end inbound message &rarr; Gemini qualification &rarr; lead scoring &rarr; Meta outbound dispatch.
- **Human Handoff & Concurrency**: Mode switching, AI pause/resume, pre-dispatch race condition guard.
- **Messaging Policies**: 24-hour customer service window enforcement.
- **Dashboard APIs**: Authentication, Leads CRM, Conversations inbox, Tags catalog, Knowledge grounding, Analytics overview.
