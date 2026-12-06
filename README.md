# LeadFlow AI — Production-Ready WhatsApp AI Lead Management Backend (Twilio Integration)

A high-performance, modular backend built with **FastAPI**, **Twilio WhatsApp API**, **SQLAlchemy 2.0 (Async)**, **PostgreSQL 17**, **Google Gemini GenAI**, and **Pydantic v2**.

Designed for digital marketing agencies running Meta Click-to-WhatsApp advertising campaigns to automatically qualify leads, answer customer questions in English/Hindi/Hinglish, compute deterministic lead scores, assign approved tags, and provide a comprehensive REST API for custom Next.js CRM dashboards.

---

## 1. System Architecture

```text
Meta Click-to-WhatsApp Ad / Organic Inquiry
                 │
                 ▼
Twilio WhatsApp Platform (Sandbox or Production Sender)
                 │  (HTTP POST Form-encoded Webhook)
                 ▼
FastAPI Webhook Service (/webhooks/twilio/whatsapp)
   ├─ X-Twilio-Signature Validation (RequestValidator)
   ├─ Event Deduplication (webhook_events table)
   ├─ Lead & Conversation Upsert
   ├─ Message Persistence (messages table)
   └─ Fast <Response></Response> TwiML Return (<200ms)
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
   └─ Outbound Dispatch via TwilioWhatsAppProvider
                 │
                 ▼
Twilio Programmable Messaging API (Outbound WhatsApp Reply)
                 │
                 ▼
Twilio Delivery Status Callbacks (/webhooks/twilio/status)
   └─ Idempotent Status Updates (sent -> delivered -> read)
```

---

## 2. Key Architectural Features

### 1. WhatsApp Provider Abstraction (`WhatsAppProvider`)
Business logic and conversation workflows are decoupled from provider SDKs using a clean Python `Protocol`:
- `TwilioWhatsAppProvider`: Production implementation utilizing Twilio Programmable Messaging and Content API.
- `MockWhatsAppProvider`: Deterministic in-memory provider for automated tests and local development.
- Alternative Meta Cloud API fallback maintained for operational flexibility.

### 2. Robust Webhook Security & Idempotency
- **Twilio Request Validation**: Authenticates `X-Twilio-Signature` using `RequestValidator`, normalizing for reverse proxies and SSL terminators.
- **Deduplication**: Inbound `MessageSid` records are registered in `webhook_events`. Duplicates return immediate empty TwiML without reprocessing.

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
- Supports Twilio Content API templates (`HX...`) for authorized re-engagement.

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
    │   │       ├── twilio.py           # Twilio inbound & status webhooks
    │   │       └── whatsapp.py         # Meta Cloud API fallback webhooks
    │   ├── core/
    │   │   ├── config.py               # Pydantic environment settings
    │   │   ├── database.py             # Async SQLAlchemy engine & session
    │   │   ├── security.py             # Argon2 password hashing & JWT
    │   │   └── logging.py              # Structured logging
    │   ├── models/                     # SQLAlchemy ORM models
    │   ├── repositories/               # Data access layer
    │   ├── services/
    │   │   ├── twilio/                 # Twilio SDK, messaging, validator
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
- Twilio Account (for Sandbox or live sender)
- Google Gemini API Key

### 1. Configure Environment
Copy `.env.example` to `.env` in `backend/`:
```bash
cp backend/.env.example backend/.env
```

Key environment variables:
```env
TWILIO_ACCOUNT_SID=your_twilio_account_sid
TWILIO_AUTH_TOKEN=your_twilio_auth_token
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
TWILIO_USE_SANDBOX=true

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

## 5. Webhook Endpoints & Twilio Setup

| Webhook | Path | Purpose |
| :--- | :--- | :--- |
| **Twilio WhatsApp Inbound** | `POST /webhooks/twilio/whatsapp` | Receives customer messages, validates signature, queues AI reply |
| **Twilio Status Callbacks** | `POST /webhooks/twilio/status` | Receives delivery receipts (`sent`, `delivered`, `read`) |

For comprehensive instructions on setting up Twilio Sandbox and testing with ngrok, see:
- [Twilio WhatsApp Sandbox Setup Guide](file:///c:/sahil/leadpilot/docs/twilio_sandbox_setup.md)
- [WhatsApp Coexistence Limitations](file:///c:/sahil/leadpilot/docs/whatsapp_coexistence_twilio.md)

---

## 6. Running Automated Tests

Run the complete test suite:
```bash
pytest
```

**Test Suite Coverage (50 Tests, 100% Passing):**
- **Twilio Integration**: Inbound webhook processing, signature validation, duplicate prevention, media messages, delivery status callbacks, status regression protection.
- **Worker & Pipeline**: End-to-end inbound message &rarr; Gemini qualification &rarr; lead scoring &rarr; Twilio outbound dispatch.
- **Human Handoff & Concurrency**: Mode switching, AI pause/resume, pre-dispatch race condition guard.
- **Messaging Policies**: 24-hour customer service window enforcement.
- **Dashboard APIs**: Authentication, Leads CRM, Conversations inbox, Tags catalog, Knowledge grounding, Analytics overview.
