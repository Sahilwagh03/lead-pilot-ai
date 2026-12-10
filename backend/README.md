# LeadFlow AI: Production-Ready WhatsApp AI Lead Management & CRM Backend

A high-performance, modular monolithic backend built with **FastAPI**, **SQLAlchemy 2.0 (Async)**, **PostgreSQL**, **Google Gemini GenAI**, and **Meta's Official WhatsApp Cloud API**.

Designed specifically for digital marketing agencies running Meta Click-to-WhatsApp advertising campaigns to automatically qualify leads, capture ad attribution, answer client inquiries in English/Hindi/Hinglish, and empower human agents via a shared dashboard inbox.

---

## 1. Architecture Overview

LeadFlow AI is structured as a modular monolith separating web request handling, background job execution, and external integrations behind clean interfaces:

```text
               +-------------------------------------------------------+
               |                  Meta WhatsApp Cloud API              |
               +-------------------------------------------------------+
                               | (Webhook Event)        ^ (Outbound)
                               v                        |
               +-------------------------------------------------------+
               |             FastAPI API Layer (/api/v1)              |
               | - HMAC Signature Check  - Auth & RBAC (Argon2 / JWT)  |
               | - Instant 200 OK Reply  - Lead & Shared Inbox APIs    |
               +-------------------------------------------------------+
                               |                        ^
                     (Enqueue) v                        | (Queries)
               +-------------------------------------------------------+
               |             PostgreSQL 16 Relational DB               |
               | - background_jobs       - leads & conversations       |
               | - webhook_events        - tags & knowledge_entries    |
               +-------------------------------------------------------+
                               ^
                       (Claim) |
               +-------------------------------------------------------+
               |              PostgreSQL Background Worker             |
               | - SKIP LOCKED Queue     - Google Gemini 2.5 Flash     |
               | - Lead Qualification    - Scoring & Auto-Tagging      |
               | - Race-Condition Guard  - Safe WhatsApp Dispatch      |
               +-------------------------------------------------------+
```

---

## 2. Directory Structure

```text
backend/
├── app/
│   ├── main.py                     # FastAPI application entrypoint
│   ├── api/
│   │   ├── v1/                     # Dashboard REST API endpoints
│   │   │   ├── auth.py             # Login, refresh, profile
│   │   │   ├── leads.py            # Lead CRM CRUD, tags & timeline
│   │   │   ├── conversations.py    # Shared inbox, pause/resume AI, assign
│   │   │   ├── tags.py             # Tag catalog management
│   │   │   ├── agents.py           # Team user accounts
│   │   │   ├── dashboard.py        # Analytics & conversion KPIs
│   │   │   ├── knowledge.py        # Ground truth knowledge entries
│   │   │   ├── campaigns.py        # Click-to-WhatsApp attribution
│   │   │   └── settings.py         # AI & business settings
│   │   └── webhooks/
│   │       └── whatsapp.py         # Meta verification & HMAC webhook
│   ├── core/
│   │   ├── config.py               # Pydantic v2 environment settings
│   │   ├── security.py             # Argon2 password hashing & JWT
│   │   ├── database.py             # Async SQLAlchemy 2.0 engine
│   │   ├── logging.py              # Redacted structured logger
│   │   └── exceptions.py           # Unified error handling
│   ├── models/                     # SQLAlchemy declarative models
│   ├── schemas/                    # Pydantic request/response schemas
│   ├── repositories/               # Pure database data-access layer
│   ├── services/
│   │   ├── whatsapp/               # Cloud API client, signature, parser, policy
│   │   ├── ai/                     # Gemini client, context builder, prompt
│   │   ├── leads/                  # Scoring engine, status machine, tagging
│   │   ├── conversations/          # Human takeover, agent replies
│   │   └── analytics/              # Aggregated dashboard metrics
│   └── workers/
│       └── worker.py               # Asynchronous PostgreSQL job worker
├── alembic/                        # Database migration scripts
├── tests/                          # Complete automated test suite
├── scripts/
│   ├── seed_data.py                # Admin user & starter data bootstrap
│   ├── run_worker.py               # Standalone worker runner
│   └── backup_db.sh                # Automated PostgreSQL backup script
├── Dockerfile                      # Multi-stage production container
├── docker-compose.yml              # Local & production compose stack
└── pyproject.toml                  # Dependencies & configuration
```

---

## 3. Technology Stack

- **Framework**: Python 3.12+ / FastAPI
- **Data Validation**: Pydantic v2 & Pydantic-Settings
- **ORM & Migrations**: SQLAlchemy 2.0 (Async) & Alembic
- **Database**: PostgreSQL 16
- **AI Engine**: Google Gemini API (Configurable: `gemini-2.5-flash`) via `google-genai` SDK
- **Authentication**: JWT (Access + Refresh Rotation) & Argon2 Password Hashing
- **Messaging**: Meta WhatsApp Business Platform (Cloud API)
- **Containerization**: Docker & Docker Compose
- **Test Framework**: Pytest & Pytest-Asyncio (36/36 tests passing)
- **Code Quality**: Ruff (0 errors)

---

## 4. Local Setup & Installation

### Prerequisites
- Python 3.12 or 3.13 installed
- PostgreSQL 16 running locally (or via Docker)

### Step 1: Clone & Configure Environment
```bash
cp backend/.env.example backend/.env
```
Edit `backend/.env` with your database and API credentials. Safe defaults are provided for local development.

### Step 2: Install Dependencies
```bash
cd backend
pip install -e .
pip install -e ".[dev]"
```

### Step 3: Run Database Migrations
```bash
alembic upgrade head
```

### Step 4: Seed Default Admin & Catalog
```bash
python scripts/seed_data.py
```
This creates:
- **Default Admin**: `admin@leadpilot.com` (Password: `Admin@123456`)
- **Default Agent**: `agent@leadpilot.com` (Password: `Agent@123456`)
- **Starter Tags**: Website Development, SEO, Meta Ads, High Intent, Callback Requested, etc.
- **Starter Knowledge Entries**: Company Overview, Services, Pricing, Working Hours.

### Step 5: Start the API Server
```bash
uvicorn app.main:app --reload --port 8000
```
API Documentation will be available at [http://localhost:8000/docs](http://localhost:8000/docs).

### Step 6: Start the Background Worker
In a separate terminal:
```bash
python scripts/run_worker.py
```

---

## 5. Docker Compose Deployment

Run the complete stack (PostgreSQL + FastAPI + Background Worker) with a single command:

```bash
docker compose up -d --build
```

View service logs:
```bash
docker compose logs -f api
docker compose logs -f worker
```

Stop stack:
```bash
docker compose down
```

---

## 6. WhatsApp Cloud API & Webhook Setup

1. **Meta App Creation**:
   - Create a Business App in the [Meta for Developers Portal](https://developers.facebook.com/).
   - Add the **WhatsApp** product.
2. **Environment Configuration**:
   - `WHATSAPP_ACCESS_TOKEN`: Permanent System User access token with `whatsapp_business_messaging` permission.
   - `WHATSAPP_PHONE_NUMBER_ID`: Found in WhatsApp > API Setup.
   - `WHATSAPP_BUSINESS_ACCOUNT_ID`: Your WABA ID.
   - `WHATSAPP_VERIFY_TOKEN`: A secret token configured in `.env`.
   - `META_APP_SECRET`: App Secret from App Settings > Basic.
3. **Webhook Configuration**:
   - Callback URL: `https://your-domain.com/webhooks/whatsapp`
   - Verify Token: Matches `WHATSAPP_VERIFY_TOKEN`
   - Subscriptions: Subscribe to `messages`.

---

## 7. Automated Testing

Run the full automated test suite (36 unit and integration tests):

```bash
cd backend
pytest -v
```

All external Meta and Gemini API requests are automatically mocked during tests, requiring zero third-party credentials.

---

## 8. Key Architectural Features

### 1. Robust Webhook Idempotency
Every incoming webhook is verified with HMAC-SHA256 and checked against the `webhook_events` table using a deterministic event ID (`msg_{wamid}` or hash). Duplicates are acknowledged with HTTP 200 immediately, guaranteeing no duplicate leads or replies.

### 2. Race-Condition-Proof Human Takeover
When an agent pauses AI or sends a manual message from the dashboard, the conversation switches to `HUMAN_ACTIVE`. The background worker verifies the conversation mode within an active transaction **immediately before dispatching an outbound message**, ensuring no conflicting AI replies if a human took control while Gemini was generating.

### 3. Progressive Qualification & Deterministic Scoring
- Captures service interest, budget, timeline, location, requirements, and callback requests progressively (one question at a time).
- Computes deterministic score (0–100) using configurable rules.
- Temperature (HOT/WARM/COLD) is independent of status.
- Terminal statuses (`CONVERTED`, `LOST`, `SPAM`) are protected and cannot be overwritten by AI.

### 4. Coexistence with WhatsApp Business Mobile App
Supports official coexistence where available. If an agent replies from the physical phone app, the detected echo event automatically transitions the conversation to `HUMAN_ACTIVE` and lead status to `HUMAN_HANDOFF`. Native WhatsApp labels are not writable via Cloud API; CRM tags are managed in PostgreSQL.

---

## 9. API Reference Summary

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Health check & service availability |
| `POST` | `/api/v1/auth/login` | Authenticate with email/password |
| `POST` | `/api/v1/auth/refresh` | Rotate JWT refresh token |
| `GET` | `/api/v1/auth/me` | Current user profile |
| `GET` | `/api/v1/leads` | List leads (search, status, temp, pagination) |
| `GET` | `/api/v1/leads/{id}` | Lead detail, qualification, tags, attribution |
| `PATCH` | `/api/v1/leads/{id}` | Update status, temperature, or assignment |
| `GET` | `/api/v1/leads/{id}/timeline` | Audit log of status changes and events |
| `POST` | `/api/v1/leads/{id}/tags` | Assign tag to lead |
| `GET` | `/api/v1/conversations` | List active conversations |
| `GET` | `/api/v1/conversations/{id}/messages` | Message history in chronological order |
| `POST` | `/api/v1/conversations/{id}/messages` | Send manual agent message (takes control) |
| `POST` | `/api/v1/conversations/{id}/pause-ai` | Temporarily pause AI automated replies |
| `POST` | `/api/v1/conversations/{id}/resume-ai` | Resume AI automated replies |
| `GET` | `/api/v1/dashboard/overview` | High-level KPIs, conversion rate, AI cost |
| `GET` | `/api/v1/dashboard/conversions` | Lead conversion funnel |
| `GET` | `/api/v1/dashboard/ai-usage` | Token usage, latency, and estimated cost |
| `GET` | `/api/v1/knowledge` | Knowledge base entries for AI grounding |
| `GET` | `/api/v1/settings` | Automation settings (AI enabled, thresholds) |
| `GET` | `/webhooks/whatsapp` | Meta webhook verification handshake |
| `POST` | `/webhooks/whatsapp` | Meta incoming message & status webhook |

---

## 10. Documentation Index

- [Database Schema & ER Diagram](file:///c:/sahil/leadpilot/docs/DATABASE_SCHEMA.md)
- [Lead Lifecycle & State Machine](file:///c:/sahil/leadpilot/docs/LEAD_LIFECYCLE.md)
- [AI Conversation Flow & Grounding](file:///c:/sahil/leadpilot/docs/AI_CONVERSATION_FLOW.md)
- [Webhook Event Flow & Deduplication](file:///c:/sahil/leadpilot/docs/WEBHOOK_EVENT_FLOW.md)
- [Outbound Message State Machine & Policies](file:///c:/sahil/leadpilot/docs/MESSAGE_STATE_MACHINE.md)
- [WhatsApp Coexistence Capability Matrix](file:///c:/sahil/leadpilot/docs/WHATSAPP_COEXISTENCE_MATRIX.md)
