# Implementation Plan: Customer Gaps & Remaining Features (Roadmap Phase 4+)

## 0. Why this plan

LeadFlow AI already has the core product: WhatsApp + Instagram inbox, AI agent with playbook and knowledge base, lead scoring, Google Meet booking, templates, broadcasts, follow-up sequences, lead import, RBAC and the AI Copilot.

What is missing is mostly **not more AI features**. It's what a paying business needs on day 1 and in week 1:

1. We can't go live for other businesses (Meta approval) or charge them (no billing).
2. Owners live on their phones, and nothing alerts them when a hot lead arrives.
3. Leads from Facebook/Instagram **Lead Ads** forms, the most common source for agencies, don't flow in.
4. Data can't flow out (no webhooks, Sheets sync or CSV export of leads).
5. Agencies can't manage clients properly (no client reports or white-label).

The phases below are ordered by "what blocks revenue first". Sizes: **S** ≈ 1–3 days, **M** ≈ 1 week, **L** ≈ 2+ weeks (one developer).

### What we found in the code (Dec 2026)

| Area | Status |
|---|---|
| Billing / subscriptions / plan limits | ❌ None |
| Transactional email (reset password, invites, alerts) | ❌ None |
| Notifications (in-app, push, email, WhatsApp alert to owner) | ❌ None |
| PWA / mobile inbox | ❌ None (no manifest or service worker) |
| Facebook / Instagram Lead Ads (`leadgen` webhook) | ❌ None |
| Outgoing webhooks / Zapier / Google Sheets sync | ❌ None (Sheets *import* only, public links) |
| Lead CSV export | ❌ None (broadcast report export only) |
| Workspace switcher | ✅ Exists (`use-organizations.ts`, `auth-context.tsx`) |
| Agency client reports / white-label | ❌ None |
| AI cost tracking | 🟡 Shown on dashboard, no per-org cap |
| Error tracking (Sentry) / API rate limiting | ❌ None / 🟡 Copilot only |
| Meta data deletion + deauthorize callbacks | ❌ Needed for App Review |
| Test suite | 🟡 96/97 pass. `test_manual_agent_message_shifts_to_human_active` fails on `main` |

---

## Phase A — Launch blockers (before the first paying customer)

### A1. Meta App Review & Tech Provider readiness — **M** (mostly non-code, long wait)
**Why:** Without approved `whatsapp_business_management`, `whatsapp_business_messaging`, `instagram_manage_messages` and `business_management` permissions, only test users can connect. Meta's wait time is the longest lead time on this plan, so start it first.

**Build:**
- Public pages: `/privacy`, `/terms`, `/data-deletion` (frontend, no login).
- Backend: Meta **data deletion callback** (`POST /api/webhooks/meta/data-deletion`, signed request → delete or anonymize that user's data → return status URL + confirmation code) and **deauthorize callback** (disable the channel, keep history).
- Screencasts for each permission (connect WhatsApp, reply in inbox, Instagram DM flow).
- Complete Business Verification and apply as a **Tech Provider**. Then switch WhatsApp connect to **Embedded Signup** (see C3).

**Done when:** a business outside our Meta app's test users can connect WhatsApp and Instagram in production.

### A2. Billing, plans & usage limits — **L**
**Why:** We can't charge yet.

**Build:**
- Tables: `plans` (code, price, limits JSON), `subscriptions` (org_id, plan, status, period_start/end, provider ids), `usage_counters` (org_id, period, ai_replies, contacts, broadcasts_sent, seats).
- Provider: **Razorpay Subscriptions** (India, UPI autopay). Keep a provider interface so Stripe can be added for international customers.
- Webhooks: `subscription.activated/charged/halted/cancelled` → update status. Reuse `webhook_events` for dedup.
- Enforcement service `PlanLimits.check(org, feature)`, used by the AI reply path, broadcasts launch, team invites and lead import. Soft limit (warning at 80%), then hard limit. AI falls back to "human only" rather than going silent.
- 14-day trial, then a read-only state with a banner if unpaid.
- Frontend: `/dashboard/billing` (plan, usage bars, invoices, upgrade).
- Meta conversation charges stay on the customer's own WABA payment method. Show estimated Meta spend (we have `message-pricing-card`) but don't resell it in v1.

**Done when:** a new org can start a trial, pay, and get limited when the plan runs out.

### A3. AI safety hardening — **M**
**Why:** One hallucinated price in front of a client's customer loses the client.
- ✅ Done in the rename change: the fallback system prompt no longer hard-codes a business name ("LeadPilot Digital Marketing Agency"). It now uses the business described in the approved knowledge.
- **Price/number guard:** after generation, extract prices, percentages and dates from the reply. If any isn't in the knowledge or playbook, regenerate without it or hand off to a human.
- **Confidence handoff:** structured output gets `needs_human: bool` + reason. Then auto-pause the AI, tag the conversation and notify (B1).
- **Per-org AI budget:** daily cap on AI replies and tokens (ties into A2). Alert at 80%.
- **Eval set:** 50 real-style conversations per vertical (English/Hindi/Hinglish), run in CI against the prompt builder with a mocked model + a weekly live run.

### A4. Production readiness — **M**
- Fix the failing test and the ruff import-order error in `scripts/seed_data.py`. Add CI (GitHub Actions: ruff, pytest, `next build`).
- Sentry (backend + frontend), structured request IDs in logs.
- API rate limiting (per IP for auth, per org for public APIs).
- Daily DB backups off-server (`scripts/backup_db.sh` exists → schedule it + upload to S3/R2) + a tested restore.
- Uptime check on `/health` + webhook ingress lag alert (background job queue depth).
- Remove demo credentials from the login page in production builds.

### A5. Transactional email — **S**
**Build:** an email provider (Resend/SES) behind `EmailSender`, plus templates for: password reset, team invite, trial ending, payment failed, daily digest (B1).
- Add **forgot password** (no flow exists today).

---

## Phase B — Week-1 customer complaints

### B1. Notifications — **M**
**Why:** Speed-to-lead is the whole value. If nobody sees a hot lead or a handoff, we've failed.

**Build:**
- `notifications` table (org_id, user_id, type, payload, read_at) + `notification_preferences`.
- Events: `lead.hot`, `conversation.needs_human`, `meeting.booked`, `broadcast.finished`, `channel.disconnected`, `template.rejected`, `plan.limit_near`.
- Channels:
  1. In-app bell + unread count (polling via react-query; SSE later).
  2. **Web push** (VAPID) via the PWA (B2).
  3. **WhatsApp alert to the owner's own number** using a utility template. This is the channel Indian SMB owners actually read.
  4. Email daily digest (A5).
- Per-user settings: which events, which channels, quiet hours (reuse `quiet_hours.py`).

### B2. Mobile-first inbox (PWA) — **M**
- `manifest.json`, service worker, icons, "Install app" prompt.
- Make Inbox, Lead detail and Notifications screens fully usable at 375px: sticky composer, swipe back, template picker as a bottom sheet.
- Push notification deep-links straight into the conversation.
- A native app is out of scope. Revisit after 50 customers.

### B3. Facebook / Instagram Lead Ads ingestion — **M**
**Why:** Agencies run lead-form ads constantly. The win is "form filled → WhatsApp message in 10 seconds".

**Build:**
- Permissions: `leads_retrieval`, `pages_manage_ads`, `pages_show_list` (add to App Review A1).
- Webhook `leadgen` on the Page → fetch the lead via Graph API → map form fields to a lead (name, phone, email, custom answers into `custom_fields`) → dedupe by phone.
- Source attribution: ad id, form id, campaign name.
- Instant first touch: send an approved template (configurable per form), which opens the conversation. The AI takes over on reply.
- Settings UI: pick Page, pick forms, map fields, pick welcome template, assign default tags/owner.
- Start a follow-up sequence on `LEAD_CREATED` with `source = lead_ad` (reuses the automations engine).

### B4. Data out: export, webhooks, Sheets — **M**
- **CSV export** of leads with current filters (streaming).
- **Outgoing webhooks**: `webhook_endpoints` (org, url, secret, events), HMAC-signed payloads, retries with backoff via `background_jobs`, delivery log in UI. Events: `lead.created`, `lead.updated`, `lead.qualified`, `meeting.booked`, `conversation.handoff`.
  - This makes Zapier/Make/n8n work without building a Zapier app.
- **Google Sheets sync** (one-way: new or updated leads → a row in the client's sheet) using the existing Google connection + `spreadsheets` scope. Agencies use this to report to clients.

### B5. Self-serve onboarding polish — **S/M**
- Industry starter playbooks (see D1) offered at step 1 of onboarding.
- "Go-live checklist" widget on the dashboard: channel connected, playbook published, a template approved, test chat done, notifications on.
- Guided test: send "Hi" from your own phone and watch the AI reply live.

---

## Phase C — Agency mode (the main market)

### C1. Agency account & client workspaces — **L**
**Why:** Agencies resell to clients. That's where the revenue multiplier is.
- `agencies` table. An agency owns many organizations (client workspaces). Agency staff get access to all, or to selected, clients without separate invites.
- Agency dashboard: all clients in one table (leads today, avg first-response time, meetings booked, AI replies used, channel health). Problems (disconnected channel, rejected template, plan limit) at the top.
- Create a client workspace from a template (copy playbook, tags, templates and sequences from an existing client).
- Billing: agency pays for N workspaces (A2 plan type `agency`).

### C2. Client reports — **M**
- Weekly/monthly report per client: leads by source (CTWA ad, Lead Ads, organic DM), response time, qualified %, meetings booked, top questions asked, broadcast results.
- Delivery: emailed PDF + a shareable read-only link + optional WhatsApp summary to the client.
- Agency branding on the report (C3).

### C3. White-label — **M**
- Per agency: logo, colors, product name, favicon, email "from" name.
- Custom domain (`app.agencyname.com`) via CNAME + automatic TLS (Caddy/Cloudflare).
- Hide "LeadFlow AI" branding on paid tier.
- Client-facing role `CLIENT_VIEWER`: read-only leads, inbox and reports.

### C4. WhatsApp Embedded Signup — **M** (after Tech Provider approval)
- Replace the manual token setup with Meta Embedded Signup, so clients create or connect a WABA and phone number in one popup. This removes the biggest setup drop-off.

---

## Phase D — Vertical packs (pick 1–2, don't do all)

### D1. Industry starter kits — **S each**
A kit = playbook + qualification questions + tags + 5 approved-ready templates + 2 follow-up sequences + scoring weights.
- Real estate (budget, location, BHK, possession timeline → site visit)
- Coaching / education (course, batch, fee range → counselling call / demo class)
- Clinics / dental / aesthetics (treatment, preferred date → appointment)
- Salons / spas (service, time → booking)
- Agency (its own leads, the current default)

### D2. Appointment booking beyond Google Meet — **M/L**
**Why:** Most non-agency verticals book **in-person** visits, not video calls.
- Resources & availability (staff/location, working hours, slot length, buffer).
- AI offers real free slots, then confirms. Reminders 24h and 2h before (utility templates). Reschedule/cancel by reply.
- No-show tracking + follow-up sequence.
- Google Calendar two-way sync for staff.

### D3. Restaurant pack — **L** (defer unless restaurants are the chosen niche)
Reservations (party size, time), WhatsApp catalog/menu, order intake → kitchen notification, payment links (Razorpay), Google review request after visit, repeat-customer broadcasts. This is a different product surface. Only build it with 3+ restaurants committed.

---

## Phase E — Remaining items from earlier plans

From `IMPLEMENTATION_PLAN_BROADCASTS_AND_FOLLOWUPS.md` §6 and `AI_COPILOT_PLAYBOOK_EDITING.md`:

| Item | Size | Notes |
|---|---|---|
| Dynamic URL buttons in templates | S | v1.1 of templates |
| Automation triggers `TAG_ADDED`, `CAMPAIGN_REPLIED`, `CAMPAIGN_NO_REPLY` | M | Connects broadcasts ↔ sequences |
| `AI_NUDGE` sequence step (AI-written in-window follow-up) | M | Behind A3 guardrails |
| A/B test variants + send-time optimisation for broadcasts | M | After enough send volume |
| Private Google Sheets/Docs import (Drive scope) | S | Same Google connection as B4 |
| Scheduled re-import / live sync from Sheet or POS | M | |
| Copilot stage 3: lead/conversation actions (status, tags, assign) | M | |
| Copilot stage 4: bulk actions | M | Needs undo + confirmation |
| Copilot analytics Q&A ("how many hot leads from Meta ads this week?") | M | Reuse analytics service |
| Per-channel playbook rules (WhatsApp vs Instagram tone) | S | Schema change |
| Personalised media per recipient, audio headers | M | Low priority |
| Twilio provider | — | Not planned |
| Instagram broadcasts | — | Not allowed by Meta |

---

## Suggested order

| Order | Items | Outcome |
|---|---|---|
| 1 | A1 (start now, runs in background), A4, A5 | Safe to put real customers on it |
| 2 | A2, A3 | Can charge, AI is trustworthy |
| 3 | B1, B2, B3 | Owners see leads instantly, Lead Ads flow in |
| 4 | B4, B5 | Data flows out, setup is self-serve |
| 5 | C1–C4 | Agencies can resell |
| 6 | D1 + one of D2/D3 | One strong vertical beyond agencies |
| 7 | Phase E | Depth on existing features |

**Rule while doing this:** get 5 paying customers during steps 1–3, not after. Let their requests re-order steps 4–7.

## Success metrics to track from day 1
- Median time to first reply to a new lead (target < 30 s).
- % leads qualified (status ≥ QUALIFIED) and meetings/appointments booked per 100 leads.
- % AI conversations handed off to a human, and why.
- Weekly active workspaces, churn, trial → paid conversion.

## Open questions for the owner
1. **Niche:** agencies only first, or agencies + one vertical (real estate / coaching / clinics)? This decides D1/D2 vs D3.
2. **Billing:** Razorpay only (India) for v1, or Stripe too? Pricing per workspace, per AI conversation, or both?
3. **Domain & email:** what domain will LeadFlow AI use (for emails, the support address and the demo logins that still say `@leadpilot.com`)?
4. **Meta status:** is Business Verification already done for the Meta app?
5. **White-label:** included in the agency plan or a paid add-on?

## Note on the rename (done)
User-facing text and docs now say **LeadFlow AI**. On purpose, these internal identifiers still say `leadpilot`. Changing them would break existing databases, deployments or sessions, so rename them later in a planned maintenance change:
- DB name `leadpilot_db`, Docker container/network names, Python package `leadpilot-backend`, logger name, OAuth broadcast channel key `leadpilot-oauth`.
- Applied Alembic migrations (003, 004), which must never be edited.
- Seed/demo emails `admin@leadpilot.com` / `agent@leadpilot.com` and test fixtures (waiting on the domain decision, question 3).
- The repo/folder name `leadpilot`.
