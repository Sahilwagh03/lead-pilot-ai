# Design.md — LeadFlow AI (LeadPilot)

## 1. System Architecture & Deployment Topology

LeadPilot is a containerized full-stack system orchestrated by [docker-compose.yml](file:///c:/sahil/leadpilot/docker-compose.yml) on a shared bridge network (`leadpilot_leadpilot_net`):

| Container | Service | Port | Command / Entrypoint | Purpose |
|---|---|---|---|---|
| `leadpilot_postgres` | `postgres` (`postgres:17-alpine`) | `5432` | `postgres` (with `pg_isready` healthcheck) | Primary relational store & durable job queue (`leadpilot_db`) |
| `leadpilot_api` | `api` (`./backend/Dockerfile`) | `8000` | `alembic upgrade head && python scripts/seed_data.py && uvicorn app.main:app` | FastAPI REST API, OAuth callbacks & Webhook ingress |
| `leadpilot_worker` | `worker` (`./backend/Dockerfile`) | — | `python scripts/run_worker.py` | Async background worker polling `background_jobs` every `0.25s` |
| `leadpilot_frontend` | `frontend` (`./frontend/Dockerfile`) | `3000` | Next.js 16 App Router | Multi-tenant SaaS dashboard UI |

---

## 2. End-to-End Request & Async Processing Flows

### 2.1 Inbound Messaging & AI Auto-Reply (WhatsApp & Instagram)

```mermaid
sequenceDiagram
    autonumber
    participant User as Customer (WA / IG)
    participant Meta as Meta Cloud / IG / Twilio
    participant API as FastAPI Webhook
    participant DB as PostgreSQL
    participant Worker as BackgroundWorker
    participant AI as Playbook v2 + Gemini
    participant Meet as Google Calendar API

    User->>Meta: Sends WhatsApp msg or IG DM / Request
    Meta->>API: POST /webhooks/whatsapp or /webhooks/instagram (HMAC X-Hub-Signature-256)
    API->>API: Verify signature & check echo
    API->>DB: Deduplicate (webhook_events) & enqueue background_jobs
    API-->>Meta: 200 OK (<200ms)

    Worker->>DB: Claim job (FOR UPDATE SKIP LOCKED)
    Worker->>DB: Resolve WhatsAppChannel or InstagramChannel -> org_id
    Worker->>DB: Upsert Lead & Conversation + persist inbound Message
    Worker->>DB: Check conv.mode != HUMAN_ACTIVE/AI_PAUSED & AI_ENABLED
    Worker->>AI: Compile active BusinessPlaybookVersion + build RuntimeContext (last 20 msgs)
    AI-->>Worker: AIAnalysisResult (reply, tags, score fields, meeting_requested)

    opt meeting_requested == true & Google Calendar connected
        Worker->>Meet: Check availability & create Google Meet event
        Meet-->>Worker: meet_link (or SlotConflictError alternative slots)
    end

    Worker->>DB: Re-read conv.mode (race-condition guard before send)
    Worker->>Meta: Dispatch reply (WhatsAppClient / InstagramClient)
    Worker->>DB: Save outbound Message, AIRun telemetry, Qualification & LeadStatusHistory
    Worker->>DB: Mark job & webhook_event COMPLETED
```

### 2.2 Race-Condition-Free Human Handoff

```mermaid
sequenceDiagram
    autonumber
    participant Agent as Human Agent (Live Inbox)
    participant API as FastAPI /conversations/{id}/messages
    participant DB as PostgreSQL
    participant Worker as BackgroundWorker (In-flight AI run)

    Note over Worker: AI inference in progress (2-5s)
    Agent->>API: POST manual reply
    API->>DB: Set conv.mode = HUMAN_ACTIVE, lead.status = HUMAN_HANDOFF
    API->>DB: Persist HUMAN_AGENT outbound Message
    API-->>Agent: 200 OK

    Note over Worker: Gemini finishes inference
    Worker->>DB: session.refresh(conv)
    alt conv.mode in (HUMAN_ACTIVE, AI_PAUSED)
        Worker-->>DB: Discard AI reply & commit without sending
    else conv.mode == AI_ACTIVE
        Worker->>DB: Dispatch AI reply
    end
```

### 2.3 OAuth Connector Lifecycles
1. **Google Calendar & Meet (`/api/v1/integrations/google/*`):**
   - Signs JWT `state` (`org_id`, `user_id`), redirects to Google OAuth (`calendar.events`, `calendar.readonly`, `userinfo.email`, `access_type=offline`, `prompt=consent`), stores `access_token` + `refresh_token` in `google_calendar_connections`, and posts `GOOGLE_MEET_OAUTH` to the popup opener.
2. **Meta WhatsApp Cloud (`/api/v1/integrations/meta/*`):**
   - Signs JWT `state` (`purpose="meta_oauth"`), opens `facebook.com/{version}/dialog/oauth` (`whatsapp_business_management`, `whatsapp_business_messaging`), exchanges code for short-lived token, upgrades to **60-day token** via `grant_type=fb_exchange_token`, discovers phone numbers, subscribes WABA webhooks, and stores credentials in `whatsapp_channels`.
3. **Separate Instagram Business Connector (`/api/v1/integrations/instagram/*`):**
   - Uses **Meta Unified Login** (`config_id=INSTAGRAM_LOGIN_CONFIG_ID` on `facebook.com/dialog/oauth` with `display=popup`, `override_default_response_type=true`), exchanges code for a **System-User Access Token (SUAT)** (expiry read from `expires_in` or `debug_token`; non-expiring when absent), resolves the Instagram professional account (Business or Creator) via `/me/assigned_instagram_accounts` — **no Facebook Page required**; the account only needs to be an asset of the business portfolio chosen in the login dialog. Subscribes the Instagram account itself to `messages,messaging_postbacks,messaging_seen` (`/{ig-user-id}/subscribed_apps`) and saves to `instagram_channels`. DMs are sent via `POST /{ig-user-id}/messages`.
   - Fallbacks: legacy Facebook Login user tokens still resolve through `/me/accounts → instagram_business_account` (Page-linked, Page subscribed instead), and pasted Instagram Login tokens (`IG…`) through `graph.instagram.com/me`. Only `IG…` tokens can be refreshed in-app (`ig_refresh_token`); expiring Meta business tokens require reconnecting.
   - Login configuration requirements (Meta App Dashboard → Instagram API → API setup with Unified login): token type *System-user access token*, assets *Instagram accounts*, permissions incl. `instagram_basic` and `instagram_manage_messages`; `INSTAGRAM_REDIRECT_URI` must be registered as a redirect URL.

---

## 3. Database Schema & Migrations

All schema changes are managed by Alembic in [backend/alembic/versions](file:///c:/sahil/leadpilot/backend/alembic/versions):

| Revision | Description |
|---|---|
| `001_initial_schema` | Core users, leads, conversations, messages, qualifications, tags, knowledge, settings, webhook events, background jobs, AI runs |
| `002_twilio_and_followup_support` | Twilio SID columns, `outbound_messages`, `followup_jobs` |
| `003_multi_tenant_foundation` | `organizations`, `organization_users`, `whatsapp_channels`, `ai_agents`, `campaign_attributions` |
| `004_playbook_models` | `business_playbooks`, `business_playbook_versions` |
| `005_conversation_memory` | `conversation_memory` rolling summary cache |
| `006_knowledge_sources` | `knowledge_sources`, `knowledge_documents` |
| `007_rbac_and_password_policy` | `roles`, `permissions`, `role_permissions`, `users.must_change_password` |
| `008_org_level_permissions` | Per-organization custom permissions (`permissions.organization_id`) |
| `009_playbook_portfolio_items` | `business_playbook_versions.portfolio_items` JSON column |
| `010_google_meet_scheduling` | `google_calendar_connections`, `lead_meetings` |
| `011_meta_whatsapp_config` | `whatsapp_channels` token, `app_secret`, `verify_token`, metadata columns |
| `012_instagram_channel` | `instagram_channels` table, nullable `leads.whatsapp_phone`, `leads.instagram_user_id`, `leads.instagram_username` |

### Core Entity Relationships

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ORGANIZATION_USERS : has
    ORGANIZATIONS ||--o{ WHATSAPP_CHANNELS : owns
    ORGANIZATIONS ||--o{ INSTAGRAM_CHANNELS : owns
    ORGANIZATIONS ||--o| GOOGLE_CALENDAR_CONNECTIONS : owns
    ORGANIZATIONS ||--o| BUSINESS_PLAYBOOKS : owns
    BUSINESS_PLAYBOOKS ||--o{ BUSINESS_PLAYBOOK_VERSIONS : versions
    ORGANIZATIONS ||--o{ LEADS : tracks
    LEADS ||--o| CONVERSATIONS : has
    LEADS ||--o| LEAD_QUALIFICATIONS : has
    LEADS ||--o{ LEAD_MEETINGS : schedules
    LEADS ||--o{ CAMPAIGN_ATTRIBUTIONS : attributed_via
    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o{ AI_RUNS : logs
```

---

## 4. Backend API & Webhook Inventory

### Webhooks (Public, Signature-Verified)
- `GET /webhooks/whatsapp` / `POST /webhooks/whatsapp` — Meta WhatsApp Cloud verification & events
- `GET /webhooks/instagram` / `POST /webhooks/instagram` — Meta Instagram DM & Message Request verification & events
- `POST /webhooks/twilio/whatsapp` / `POST /webhooks/twilio/status` — Twilio WhatsApp webhook & delivery status callbacks

### REST API (`/api/v1`)
- **Health & Auth:** `GET /health`, `POST /auth/login`, `POST /auth/register`, `POST /auth/refresh`, `POST /auth/logout`, `POST /auth/change-password`, `GET /auth/me`
- **Organizations & RBAC:** `/organizations`, `/organizations/{id}`, `/organizations/{id}/channels`, `/organizations/{id}/members`, `/rbac/permissions`, `/rbac/roles`
- **Playbook & AI Setup:** `/playbook`, `/playbook/draft`, `/playbook/validate`, `/playbook/publish`, `/playbook/versions`, `/playbook/rollback/{version_id}`, `/agent-setup/extract`, `/agents`, `/agents/test-chat`
- **Knowledge Base & Imports:** `/knowledge`, `/knowledge/{id}`, `/knowledge/import/text`, `/knowledge/import/website`, `/knowledge/import/file`, `/knowledge/import/portfolio`, `/knowledge/import/sources`, `/knowledge/import/{source_id}/markdown`, `/knowledge/import/{source_id}/populate-playbook`
- **Leads, Tags & Campaigns:** `/leads`, `/leads/{id}`, `/leads/{id}/tags`, `/leads/{id}/timeline`, `/tags`, `/campaigns`
- **Inbox & Meetings:** `/conversations`, `/conversations/{id}`, `/conversations/{id}/messages`, `/conversations/{id}/pause-ai`, `/conversations/{id}/resume-ai`, `/conversations/{id}/assign`, `/meetings`, `/meetings/{meeting_id}/cancel`
- **Integrations:**
  - Google: `/integrations/google/status`, `/connect-url`, `/callback`, `/disconnect`
  - Meta WhatsApp: `/integrations/meta/status`, `/connect-url`, `/callback`, `/discover-numbers`, `/connect`, `/disconnect`, `/channels/{phone_number_id}`, `/test-message`, `/templates`
  - Instagram: `/integrations/instagram/status`, `/connect-url`, `/callback`, `/connect`, `/settings`, `/refresh-token`, `/sync-requests`, `/disconnect`
- **Analytics & Settings:** `/dashboard/overview`, `/dashboard/lead-status`, `/dashboard/lead-temperature`, `/dashboard/ai-usage`, `/dashboard/lead-sources`, `/dashboard/service-interests`, `/dashboard/conversions`, `/dashboard/agent-performance`, `/settings`

---

## 5. Configuration & Environment Variables

Defined in [backend/app/core/config.py](file:///c:/sahil/leadpilot/backend/app/core/config.py) and [.env.example](file:///c:/sahil/leadpilot/backend/.env.example):

| Group | Variables |
|---|---|
| **App & Database** | `APP_NAME`, `APP_ENV`, `DEBUG`, `PORT`, `HOST`, `DATABASE_URL`, `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `DATABASE_POOL_TIMEOUT`, `CORS_ORIGINS`, `FRONTEND_URL` |
| **Security (JWT)** | `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS` |
| **AI (Gemini)** | `GEMINI_API_KEY`, `GEMINI_MODEL`, `AI_ENABLED`, `AI_CONTEXT_ENGINE` (`v1`/`v2`), `AI_MAX_HISTORY_MESSAGES`, `AI_MAX_OUTPUT_TOKENS`, `AI_TEMPERATURE` |
| **WhatsApp (Meta / Twilio)** | `MESSAGING_PROVIDER`, `META_APP_ID`, `META_APP_SECRET`, `META_REDIRECT_URI`, `META_GRAPH_API_VERSION`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_VERIFY_TOKEN`, `TWILIO_*` |
| **Instagram (Unified Login)** | `INSTAGRAM_LOGIN_CONFIG_ID`, `INSTAGRAM_REDIRECT_URI`, `INSTAGRAM_VERIFY_TOKEN`, `INSTAGRAM_GRAPH_API_VERSION` |
| **Google Meet** | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` |
| **Worker & Policies** | `DEFAULT_TIMEZONE`, `CUSTOMER_SERVICE_WINDOW_HOURS` (24), `CTWA_SERVICE_WINDOW_HOURS` (72), `WORKER_POLL_INTERVAL_SECONDS`, `WORKER_MAX_CONCURRENT_JOBS`, `WORKER_JOB_LOCK_TIMEOUT_SECONDS`, `WORKER_MAX_RETRIES` |

---

## 6. Frontend Architecture & UI Design System

### 6.1 Stack & Directory Layout
- **Stack:** Next.js `16.5.0` (App Router + Turbopack), React `19.3.1`, TypeScript `5`, Tailwind CSS v4, `shadcn` (Base UI / Radix), `@tanstack/react-query` v5, `axios` (with automatic JWT refresh & retry queue in [axios.ts](file:///c:/sahil/leadpilot/frontend/src/lib/axios.ts)), `lucide-react`, `sonner`.
- **Structure:**
  - `frontend/src/app/dashboard/*`: Route pages
  - `frontend/src/components/ui/*`: Reusable `shadcn` design primitives
  - `frontend/src/components/layout/app-shell.tsx`: Authenticated shell, workspace switcher, sidebar & header breadcrumbs
  - `frontend/src/components/integrations/*` & `components/meetings/*` & `components/playbook/*`: Feature components
  - `frontend/src/hooks/*`: Typed React Query hooks per domain
  - `frontend/src/constants/index.ts` & `src/types/api.ts`: Centralized API endpoints & TypeScript contracts

### 6.2 Theme Tokens & Visual System ([globals.css](file:///c:/sahil/leadpilot/frontend/src/app/globals.css))
- **Color Tokens:**
  - Primary Accent: `#0057e7` (Light) / `#1a75ff` (Dark)
  - Surfaces: Light (`oklch(1 0 0)` card/bg) and Dark (`oklch(0.145 0 0)` bg, `oklch(0.205 0 0)` card/sidebar, `oklch(1 0 0 / 10%)` borders)
  - Brand Gradient (`.bg-brand-gradient`): Deep Navy (`#020b26` → `#04143c` → `#0038a8`) with electric blue radials
- **Typography:** `Geist Sans` (`--font-sans` / `--font-heading`) and `Geist Mono` (`--font-mono` for phone numbers, IDs, webhook paths, scores)
- **Layout & Accessibility Invariants:**
  - `Sidebar` spacer uses `shrink-0` and `SidebarInset` (`<main>`) uses `min-w-0 overflow-x-hidden` in [sidebar.tsx](file:///c:/sahil/leadpilot/frontend/src/components/ui/sidebar.tsx) so tables never push content under the fixed sidebar.
  - Multi-field modals (`Add Knowledge Entry`, `Lead Details`) use `max-h-[85vh]`–`90vh`, `min-w-0` on CSS grid children, pinned headers/footers (`mx-0 mb-0` overriding `DialogFooter` negative margins), and edge-aligned scrollbars.
  - OAuth buttons (`Continue with Google`, `Continue with Instagram`) pair `variant="outline"` with `text-zinc-900 dark:text-white` for legibility in both light and dark modes.
  - Multiline list editors (e.g., Playbook `Restrictions (one per line)`) preserve raw newlines/spaces during `onChange` and normalize whitespace on `onBlur`.
