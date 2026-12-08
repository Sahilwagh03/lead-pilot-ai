# Product.md — LeadFlow AI (LeadPilot)

## 1. Product Vision & Overview

**LeadFlow AI (LeadPilot)** is a multi-tenant, AI-powered conversational Lead Management & CRM platform built for digital marketing agencies and growth-focused businesses. It connects **WhatsApp Business** and **Instagram Business (DMs & Message Requests)** to a business-grounded **Google Gemini AI agent**, enabling workspaces to:
- Respond immediately in **English, Hindi, or Hinglish** (mirroring the lead's exact language and script).
- Qualify leads naturally without interrogation, showcase relevant **portfolio/past work** links, and auto-book **Google Meet** discovery calls.
- Score and classify leads deterministically (`HOT`, `WARM`, `COLD`), apply allowlisted tags, and track Meta Click-to-WhatsApp Ad (CTWA) attribution.
- Hand off seamlessly to human agents in a unified, race-condition-safe **Live Inbox**.

---

## 2. User Roles & RBAC Permissions Matrix

LeadPilot supports platform-level `UserRole` (`ADMIN` = SuperAdmin across workspaces) and per-organization `OrganizationRole` (`OWNER`, `ADMIN`, `MANAGER`, `AGENT`) plus custom organization roles (`roles` / `permissions` tables).

### Built-in Permissions ([rbac/service.py](file:///c:/sahil/leadpilot/backend/app/services/rbac/service.py))

| Permission Code | Category | OWNER | ADMIN | MANAGER | AGENT | Description |
|---|---|---|---|---|---|---|
| `leads:read` | LEADS | Yes | Yes | Yes | Yes | View leads pipeline and qualification details |
| `leads:write` | LEADS | Yes | Yes | Yes | Yes | Update lead status, temperature, and assignments |
| `inbox:read` | INBOX | Yes | Yes | Yes | Yes | Read live WhatsApp & Instagram conversations |
| `inbox:reply` | INBOX | Yes | Yes | Yes | Yes | Send manual replies, templates, and pause/resume AI |
| `playbook:read` | PLAYBOOK | Yes | Yes | Yes | Yes | View business playbook and test-chat sandbox |
| `playbook:write` | PLAYBOOK | Yes | Yes | Yes | No | Edit draft playbook and import knowledge |
| `playbook:publish` | PLAYBOOK | Yes | Yes | No | No | Publish playbook live or roll back versions |
| `team:read` | TEAM | Yes | Yes | Yes | No | View organization members and roles |
| `team:write` | TEAM | Yes | Yes | No | No | Add, update, or remove organization members |
| `roles:manage` | TEAM | Yes | Yes | No | No | Create, edit, and delete custom roles & permissions |
| `channels:manage` | CHANNELS | Yes | Yes | No | No | Connect and configure WhatsApp, Instagram & Google channels |
| `analytics:read` | ANALYTICS | Yes | Yes | Yes | No | View dashboard KPIs and AI usage telemetry |

---

## 3. Core Product Capabilities & Functional Rules

### 3.1 Multi-Channel Messaging Connectors

#### A. WhatsApp Business Connector
- **Providers:** Meta WhatsApp Cloud API (primary, per-org credentials in `whatsapp_channels` with `.env` fallback) and Twilio WhatsApp (`twilio_whatsapp`).
- **Connection Methods:**
  1. One-click **Continue with Meta** OAuth (`whatsapp_business_management`, `whatsapp_business_messaging`), automatically upgrading short-lived OAuth tokens to **60-day long-lived tokens** via `fb_exchange_token`, discovering WABA phone numbers, and subscribing app webhooks.
  2. Manual **Access Token + Phone Number ID + WABA ID** configuration with number discovery and test message verification.
- **Messaging Windows & Template Enforcement:**
  - Standard inbound message opens a **24-hour** `customer_service_window_expires_at`.
  - Meta Click-to-WhatsApp Ad (`referral` present) opens a **72-hour** CTWA service window.
  - Outside an active window, manual free-form text sends are blocked (`400 BadRequestException`) and agents must send an **APPROVED** Meta WhatsApp template with `{{1}}` variable substitution.
- **WhatsApp Templates (`/dashboard/templates`):** List synced templates from Meta Graph API (`APPROVED`, `PENDING`, `IN_APPEAL`, `REJECTED`, `PAUSED`), view rejection reasons, compose new templates with live preview (`UTILITY`, `MARKETING`, `AUTHENTICATION`, quick-reply/URL buttons), submit for review, and delete.

#### B. Separate Instagram Business Connector (DMs & Message Requests)
- **Independent Login:** Uses **Meta Unified Login (`INSTAGRAM_LOGIN_CONFIG_ID`)** completely separate from WhatsApp credentials (`instagram_channels` table). Workspaces can connect WhatsApp only, Instagram only, or both under different accounts.
- **Message Requests Handling:**
  - Real-time DMs and Message Requests arrive via `POST /webhooks/instagram` (`messages` field).
  - On-demand **Sync Requests** (`POST /api/v1/integrations/instagram/sync-requests`) pulls pending Message Requests (`folder=other`) that arrived prior to connection.
  - Sending an AI or manual reply to the sender's `IGSID` automatically accepts/moves the thread out of Instagram Message Requests into the active inbox.
  - Per-channel **Auto-reply to Message Requests** toggle (`auto_reply_requests`) lets admins decide whether new Message Requests receive automatic AI replies or only get logged to the Inbox.
- **Channel Constraints:** Enforces Instagram's **24-hour messaging window** (no paid templates on Instagram) and **1,000-character** message cap (`InstagramClient` truncates cleanly if exceeded).

---

### 3.2 Business Playbook v2 & Knowledge Grounding

- **Playbook Structure (`business_playbook_versions`):**
  1. **Company Profile:** Business name, industry, description, website, operating hours, locations, target customers.
  2. **Services & Pricing:** Structured catalog (`starting_price`, `currency`, `pricing_conditions`, `included_features`).
  3. **Portfolio & Past Work (`portfolio_items`):** Google Drive folders and individual video/file sample links shared by the AI when leads ask for samples or proof of work.
  4. **Communication Config:** `assistant_name`, `tone`, `greeting_style`, `response_length`, `language_preferences`, `communication_restrictions`.
  5. **Qualification Config:** `max_questions_per_message` and ordered `target_fields` (`name`, `type`, `required`, `prompt`).
  6. **Business Policies / FAQs:** Topic-policy pairs for strict truth grounding.
  7. **Handoff Config:** Trigger phrases and `handoff_message`.
  8. **Additional Knowledge:** Free-form markdown guidelines and extracted business context.
- **Version Lifecycle:**
  - Edits always target a `DRAFT` version (`PUT /api/v1/playbook/draft`).
  - `POST /api/v1/playbook/validate` checks completeness before publishing.
  - `POST /api/v1/playbook/publish` compiles the prompt via `PromptCompilerService`, stores `compiled_prompt` + SHA-256 `content_hash`, sets `BusinessPlaybook.active_version_id`, and archives the previous published version.
  - `POST /api/v1/playbook/rollback/{version_id}` restores any prior version.
- **AI Onboarding & Knowledge Import:**
  - Plain-language extraction (`POST /api/v1/agent-setup/extract`).
  - Website crawler (`POST /api/v1/knowledge/import/website`) compiles pages into downloadable `.md` files and optionally populates the draft playbook.
  - Document upload (`POST /api/v1/knowledge/import/file` for PDF, DOCX, TXT, MD), raw text import, and Google Drive portfolio import (`POST /api/v1/knowledge/import/portfolio`).
- **Knowledge Base (`/dashboard/knowledge`):** Full CRUD for structured `KnowledgeEntry` records (`BUSINESS_INFO`, `SERVICES`, `PRICING`, `FAQ`, `PROCESS`, `POLICIES`, `CONTACT`, `OTHER`) plus imported source history and `.md` export.

---

### 3.3 Lead Qualification, Deterministic Scoring & Lifecycle

#### Deterministic Scoring ([scoring.py](file:///c:/sahil/leadpilot/backend/app/services/leads/scoring.py))
`LeadScoringEngine.calculate_score` computes a `0–100` score from accumulated `LeadQualification` data and the latest `AIAnalysisResult`:

| Signal | Points |
|---|---|
| Interested service identified | `+15` |
| Budget range provided (`budget_min` or `budget_max`) | `+20` |
| Timeline provided | `+15` |
| Urgent / within 30 days bonus (`urgent`, `immediate`, `asap`, `30_days`, `this month`, `1 month`) | `+20` |
| Callback requested | `+20` |
| Explicit buying intent | `+10` |

**Temperature Thresholds:**
- **HOT:** `score >= 70`
- **WARM:** `40 <= score < 70`
- **COLD:** `score < 40`

#### Lead Lifecycle State Machine ([status_machine.py](file:///c:/sahil/leadpilot/backend/app/services/leads/status_machine.py))
- **Statuses:** `NEW` → `AI_ENGAGED` → `QUALIFYING` → `QUALIFIED` → `FOLLOW_UP_REQUIRED` / `HUMAN_HANDOFF` → Terminal (`CONVERTED`, `LOST`, `SPAM`).
- **Auditability:** Every status change writes a `LeadStatusHistory` row recording `changed_by` (`AI`, `USER:<uuid>`, `BUSINESS_APP`) and `reason`.
- **Post-Handoff Grace Window:** When a lead enters `HUMAN_HANDOFF`, the AI supports up to **4** follow-up replies (e.g., to complete a requested Google Meet booking) before automatically switching `Conversation.mode` to `HUMAN_ACTIVE`.

---

### 3.4 Google Calendar & Google Meet Auto-Scheduling
- **Workspace OAuth:** Per-org `GoogleCalendarConnection` (`google_calendar_connections`) connected via popup OAuth (`GET /api/v1/integrations/google/connect-url`).
- **AI Auto-Booking:** When the AI sets `meeting_requested: true` and `meeting_datetime_iso` (ISO 8601 with timezone), the worker checks calendar conflicts (`GoogleMeetService.schedule_meet_for_lead`), creates a Google Calendar event with a `meet.google.com` conference link, persists `LeadMeeting` (`booked_by="AI"`), and appends the confirmation + Meet link to the reply. If the slot conflicts, `SlotConflictError` returns alternative open slots for the AI to propose.
- **Manual Scheduling & Management (`/dashboard/meetings` & Inbox/Lead Modals):** Team members can view KPIs (`Total`, `Scheduled`, `Completed`, `Cancelled`), join Meet links, schedule meetings (with optional WhatsApp notification), and cancel sessions.

---

### 3.5 Live Inbox & Human Handoff (`/dashboard/inbox`)
- Unified view of **WhatsApp** (`WA`) and **Instagram** (`IG`) threads with channel toggle (`All`, `WhatsApp`, `Instagram`) and mode filter (`ALL`, `AI_ACTIVE`, `HUMAN_ACTIVE`, `AI_PAUSED`).
- **Manual Reply Takeover:** Sending a manual reply automatically transitions the conversation to `HUMAN_ACTIVE`, updates `lead.current_status` to `HUMAN_HANDOFF` (if previously automated), and dispatches via `WhatsAppClient` or `InstagramClient`.
- **AI Controls:** `Pause AI` (optional duration) and `Resume AI` per conversation, plus `Assign` to an organization team member.

---

### 3.6 CTWA Campaigns & Analytics (`/dashboard` & `/dashboard/campaigns`)
- **Dashboard Overview:** Total leads, qualified/converted metrics, lead status breakdown, temperature breakdown, AI run usage (tokens, latency, error rate), lead sources, service interests, and agent performance.
- **Campaign Attribution (`/dashboard/campaigns`):** Lists `CampaignAttribution` records with `source_type`, `source_id`, `source_url`, `ctwa_clid`, active **72h CTWA Window** indicator, and one-click navigation into the attributed conversation.

---

## 4. Product Navigation Map

| Route | Page | Key User Actions |
|---|---|---|
| `/login`, `/register` | Authentication | Sign in, register workspace, forced initial password reset |
| `/dashboard` | Overview | View KPIs, status/temperature charts, AI usage telemetry |
| `/dashboard/onboarding` | AI Onboarding | Crawl website, upload docs, or describe business to bootstrap playbook |
| `/dashboard/playbook` | Business Playbook | Edit draft sections, manage portfolio, test chat, validate, publish, rollback |
| `/dashboard/knowledge` | Knowledge Base | CRUD knowledge entries, import text/website/docs, download `.md` |
| `/dashboard/leads` | Leads Pipeline | Filter/search leads, view AI qualification & tags, schedule/cancel Meets |
| `/dashboard/inbox` | Live Inbox | Filter WA/IG & mode, chat manually, send templates, pause/resume AI |
| `/dashboard/meetings` | Meetings | Filter sessions, schedule with lead picker, join Meet, cancel |
| `/dashboard/campaigns` | Campaigns | Inspect CTWA ad attributions & open attributed inbox chats |
| `/dashboard/templates` | Templates | Browse Meta templates, create/preview/submit templates, delete |
| `/dashboard/team` | Team & Access | Invite members, create custom RBAC roles, assign permissions |
| `/dashboard/settings` | Settings | Manage org profile, password, Google Meet, WhatsApp & Instagram connectors |
