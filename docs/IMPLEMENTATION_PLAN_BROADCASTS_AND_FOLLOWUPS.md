# Implementation Plan: Broadcast Campaigns + Follow-Up Sequences (Roadmap Phase 3)

> Status: **Implemented (M1–M8)** on branch `feat/broadcasts-followups`. See *Implementation status* below.
> Builds on: `Product.md`, `Design.md`, `docs/MESSAGE_STATE_MACHINE.md`, `docs/DATABASE_SCHEMA.md`.
> Order: **Part 0 (shared foundations)** → **Part C (Lead import)** → **Part A (Broadcasts)** → **Part B (Follow-up sequences)**.
> Revision 2: quiet hours are optional and **off by default**; restaurant use cases added; new **Part C: import leads from Excel/CSV, documents or links, with AI**, plus an AI campaign assistant.
> Revision 3: **media headers are in v1** (food photos, offer posters, menu PDFs, short videos) for campaigns and follow-ups (§0.10).

---

## Implementation status

| Milestone | What shipped | Where |
|---|---|---|
| M1 Foundations | Opt-out/consent, per-workspace lead identity, custom fields, message origin, messaging settings, media library, STOP/START keywords, Meta 131050 auto opt-out, scheduler tick | migration 017, `services/messaging/*`, `api/v1/messaging.py`, Settings → Messaging |
| M2 Import backend | Excel/CSV/DOCX/PDF/TXT parsing, Google Sheets/Docs/Drive/Dropbox links (SSRF-safe), AI column mapping with rule fallback, AI contact extraction from text (phones must appear in the source), validation, batched import with tags + consent attestation, 30-day row retention | migration 018, `services/imports/*`, `api/v1/lead_imports.py` |
| M3 Import UI | Upload / link / paste, column review, problem rows + CSV, consent checkbox, "send a campaign to this list" | `/dashboard/leads/import` |
| M4 Broadcast backend | Audience filters (tags, status, temperature, import list, custom fields), recipient snapshot, throttled batch dispatch, quiet hours, daily cap, per-lead frequency cap, retries, auto-pause on high failure, delivery/read/reply tracking, AI campaign assistant, test send, scheduling | migration 019, `services/broadcasts/*`, `api/v1/broadcasts.py` |
| M5 Broadcast UI | List, draft editor with AI "describe your campaign", template + media + variables + live preview, launch/schedule dialog, results with filters and CSV | `/dashboard/broadcasts`, `/dashboard/broadcasts/view?id=` |
| M6 Automation backend | Triggers NO_REPLY, MEETING_BOOKED (incl. reminders before start), STATUS_CHANGED, CUSTOM_DATE (birthdays), MANUAL; text / template / text-or-template steps; exits on reply, status, meeting, opt-out; old `followup_jobs` removed | migration 020, `services/automations/engine.py`, `api/v1/automations.py` |
| M7 Automation UI | Sequence list with on/off, 4 recipes, editor, enrollments, add leads by hand | `/dashboard/automations` |
| M8 Tests | 41 unit tests for the new code; full suite 105 pass (2 pre-existing environment failures) | `tests/unit/test_messaging_foundations.py`, `tests/unit/test_phase3.py` |

**Turning it on.** Features are off by default. Set in `backend/.env`, then recreate the containers (`docker compose up -d --build api worker frontend`):
`LEAD_IMPORT_ENABLED=true`, `BROADCASTS_ENABLED=true`, `AUTOMATIONS_ENABLED=true`. Run `alembic upgrade head` (017–020). `openpyxl` was added to `pyproject.toml`, so the API/worker images must be rebuilt.

**Deviations from the plan.** Defaults were used for the open questions (reply handling = AI, launch = owner/admin, editors = owner/admin/manager, daily cap 1000, frequency cap 2 per 7 days). Step delays are measured from the trigger time (not from the previous step). The 250-recipient first-send cap was not added; the daily cap covers it.

---

## 0. Summary

| | Part C: Lead import | Part A: Broadcast campaigns | Part B: Follow-up sequences |
|---|---|---|---|
| Goal | Bring an existing customer list (Excel, CSV, Google Sheet, Word/PDF, link) into LeadFlow. AI works out which column is what. | Send an approved WhatsApp template to a chosen group of leads, safely and at a controlled rate, and track what happened. AI can suggest the audience and draft the message. | Automatically nudge or remind leads based on what they did (or didn't do), and stop the moment they reply |
| Who starts it | A person uploads a file or pastes a link | A person, once (launch or schedule) | A trigger, for each lead, continuously |
| Channels | — (creates WhatsApp leads) | WhatsApp (Meta Cloud API) only | WhatsApp and Instagram (Instagram is limited to the 24h window) |
| New tables | `contact_imports`, `contact_import_rows` | `broadcast_campaigns`, `broadcast_recipients` | `automation_sequences`, `automation_steps`, `automation_enrollments` |
| Migration | `018_contact_imports` | `019_broadcast_campaigns` | `020_automation_sequences` |
| Effort | ~5 days | ~6–7 days | ~7 days |

Part 0 (opt-out, consent, per-workspace phone uniqueness, custom fields, template variables, message origin, delivery tracking, settings, permissions, media assets for photo/video/PDF headers, migration `017_messaging_foundations`) is ~4–5 days, so the total is about 24–26 days, including testing.

### Who this is for (examples the design must support)
The feature is not specific to agencies. Wording, variables and filters stay generic ("customer", "custom fields"), so any business fits.

| Business | Broadcast examples | Follow-up examples | Where the contacts come from |
|---|---|---|---|
| **Digital marketing agency** | Festive offer on SEO packages to warm leads; new service launch | No-reply nudge after a price enquiry; Google Meet reminders | Leads already in LeadFlow (WhatsApp, Instagram, ads) |
| **Restaurant / café / cloud kitchen** | Weekend buffet offer; new menu; festival specials; "Happy hours 7–10 PM tonight" to regulars | Birthday or anniversary offer on the day; "We miss you" after 30 days without a visit; thank-you after an order enquiry | Excel export from the POS or billing software, a Google Sheet of loyalty-card members, a feedback-form list |
| **Clinic / salon / gym** (same tools) | Seasonal packages, membership renewals | Appointment reminders, renewal nudges | Excel register, booking-software export |

For restaurants, the late-evening send ("offer valid till 11 PM tonight") is normal. That is why quiet hours are **off by default** (§0.5).

### How it fits into today's system
```
                         ┌──────────────── Scheduler tick (every 30s, inside the worker) ───────────────┐
                         │  • due campaigns  → enqueue BROADCAST_DISPATCH                               │
                         │  • due enrollments → enqueue AUTOMATION_RUN_STEP (keyed by conversation_id)  │
                         └──────────────────────────────────────────────────────────────────────────────┘
                                             │                                   │
Owner launches campaign ──► broadcast_recipients (frozen audience)        automation_enrollments
                                             │                                   ▲     │
                             BROADCAST_DISPATCH job                  enroll on   │     │ cancel on
                             (sends one rate-limited batch,          outbound /  │     │ inbound reply,
                              then re-enqueues itself)               meeting /   │     │ opt-out, handoff,
                                             │                       status      │     │ terminal status
                                             ▼                                   │     ▼
                         WhatsAppClient.send_template_message  ◄──────── same send path ────────►
                                             │
                                  messages (origin = CAMPAIGN / AUTOMATION)
                                             │
             Meta status webhook ─► PROCESS_WHATSAPP_STATUS ─► messages.delivery_status
                                                             └► broadcast_recipients.status (+ error code)
             Inbound reply        ─► PROCESS_WHATSAPP_MESSAGE ─► mark recipient REPLIED, cancel enrollments,
                                                                 detect STOP keyword → opt-out
```

---

## 1. What exists today (and what this plan changes)

| Item | Where | State today | Plan |
|---|---|---|---|
| `followup_jobs` table + `FollowupJob` model | `models/followup_job.py`, migration 002 | **Nothing uses it.** No organization column. | Replace it with `automation_enrollments`. Drop the table in `020` (check it is empty first). |
| `FollowUpService.schedule_followup` | `services/leads/followup_service.py` | Enqueues `SEND_FOLLOWUP`, but **no handler runs that job type** (the worker logs "Unrecognized job type"). Nothing calls the service. | Delete it and replace it with `AutomationService`. |
| `AutomationSetting.follow_up_settings` | `models/settings.py` | One **global** row, not per workspace (`enabled: false`, `inactivity_hours`, `template_name`). | Stop reading it. Per-workspace config moves to `messaging_settings` (§0.5). |
| `outbound_messages` | `models/outbound_message.py` | Twilio-only audit table. | Leave as is. Broadcasts are Meta-only in v1. |
| `campaign_attributions` + `/dashboard/campaigns` | `api/v1/campaigns.py`, `campaigns/page.tsx` | Click-to-WhatsApp **ad attribution**, read-only. | Keep. It becomes the "Ad attribution" tab next to the new "Broadcasts" tab. |
| Templates | `MetaWhatsAppService.list_templates` | Fetched live from Meta on every call. Not stored. Counts body `{{n}}` only. | Keep live fetch. Campaigns and steps store a **snapshot** of the template they use (§0.2). |
| Template send | `WhatsAppClient.send_template_message(components=…)` | Works. The manual inbox path passes body variables only. | Reuse it, with a shared component builder (§0.2). |
| Delivery receipts | `handle_whatsapp_status_job` | Updates `messages.delivery_status`. Meta error codes are parsed (`ParsedStatus.error_details`) but **thrown away**. | Also update the recipient row and store the error code (§0.4). |
| Worker | `workers/worker.py` | One job at a time. No periodic scheduler. Per-conversation ordering through `conversation_id`. | Add a scheduler tick. Keep batches short so inbound AI replies aren't delayed (§0.6). |
| Opt-out | — | **Does not exist.** | Add it. Required before any marketing send (§0.1). |

---

# PART 0: Shared foundations (build first)

## 0.1 Opt-out (consent)
Marketing messages without a working opt-out put the WhatsApp number's quality rating, and the number itself, at risk. This ships before any broadcast.

**Lead columns** (migration `017`):
- `marketing_opt_out_at TIMESTAMPTZ NULL`
- `marketing_opt_out_source VARCHAR(32) NULL`: `KEYWORD`, `META_BLOCKED`, `AGENT`, `IMPORT`

**How a lead gets opted out:**
1. **Keyword:** an inbound message whose whole text, after trimming and lowercasing, matches the workspace's keywords. The defaults are `stop`, `unsubscribe`, `opt out` and `band karo`, and the list can be edited (§0.5). The AI does not reply to it. Instead the workspace's confirmation text is sent, which is allowed because the window is open.
2. **Meta signal:** a send fails with Meta's "user stopped marketing messages" error (code `131050`; confirm against Meta's current error list during implementation). Opted out automatically.
3. **Agent:** an "Opt out of marketing" toggle on the lead detail. `leads:write` can set it. Only OWNER/ADMIN can clear it, and that is logged in `LeadStatusHistory`-style audit.

**Consent columns** (for imported contacts, Part C): `consent_source VARCHAR(32) NULL` (`INBOUND_MESSAGE` for anyone who messaged first; `IMPORT_ATTESTED` for imported contacts) and `consent_at TIMESTAMPTZ NULL`. Leads who messaged the business are treated as consented. Imported leads are consented only through the attestation in §C2.

**Effect:** opted-out leads are always excluded from broadcasts and MARKETING template steps. Their active enrollments are cancelled with the reason `OPTED_OUT`. Normal conversation (AI and human replies inside the window) is unaffected. Opt-out covers marketing, not service.

## 0.2 Template snapshot + variable mapping (one resolver for both parts)
**Snapshot** (JSON on campaign and step): `name`, `language`, `category`, `header_format` (`NONE` | `TEXT` | `IMAGE` | `VIDEO` | `DOCUMENT`), `header_text`, `body_text`, `footer_text`, `buttons`, `variable_count`, `snapshot_at`.
- When saving and again at launch, re-fetch the template from Meta and require `status == APPROVED`. If the body text changed since the snapshot, show "template changed, re-check variables".
- **v1 supports:** body variables, text header variables, **media headers (image, video, document; §0.10)**, and quick-reply / static URL buttons. Only templates with **dynamic URL buttons** are greyed out with "not supported for campaigns yet".
- `_normalize_template` in `meta_whatsapp.py` keeps the header `format` (today it only reads header `text`), so the UI knows a template needs an image, video or document.
- **Media header value:** a campaign or step stores `header_media = {"asset_id": "<media_assets.id>"}`, or a public `{"link": "https://…"}` the user pasted. It's the same image for every recipient in v1. `build_components` adds the `header` component with `{"type": "image", "image": {"id": "<meta media id>"}}` (or `link`, `video`, `document` with a `filename` such as `Menu.pdf`). The wizard won't continue until a template with a media header has its media chosen.

**Variable mapping:** each `{{n}}` maps to one source:

| Source | Example | Fallback |
|---|---|---|
| `STATIC` | "20% off this week" | — |
| `LEAD_NAME` | lead.name | required fallback text, e.g. "there" |
| `LEAD_FIRST_NAME` | first word of lead.name | required fallback |
| `INTERESTED_SERVICE` | qualification.interested_service | required fallback |
| `BUSINESS_NAME` | active playbook company_profile.business_name | — |
| `MEETING_TIME` | meeting start in the org's timezone (reminders only) | — |
| `MEETING_LINK` | meeting.meet_link (reminders only) | — |
| `CUSTOM_FIELD:<key>` | e.g. favourite dish, loyalty points, city (§0.9) | required fallback text |

New module `services/messaging/template_renderer.py`:
- `resolve_variables(mapping, lead, ctx) -> list[str]`
- `build_components(snapshot, values) -> list[dict]`, the Meta `components` payload
- `render_preview(snapshot, values) -> str`, the text stored in `messages.content` and shown in the inbox

The inbox manual template send switches to this builder too, so there is one place that builds Meta payloads.

## 0.3 Message origin
Add to `messages`:
- `origin_type VARCHAR(16) NULL`: `CAMPAIGN` or `AUTOMATION`
- `origin_id UUID NULL` (indexed): the campaign id or the enrollment id

Add `SenderType.AUTOMATION`. The column is a non-native enum, so this needs no DB change. The inbox shows these messages with a small "Campaign: Diwali offer" or "Automation: No-reply nudge" label. Analytics can tell them apart from AI and human messages.

**Conversation mode is not changed** by campaign or automation sends. Unlike a manual reply, they do not switch to `HUMAN_ACTIVE`. What happens to the reply is decided by the campaign's or sequence's reply-handling setting (§A4).

## 0.4 Delivery tracking with error codes
Extend `handle_whatsapp_status_job`:
1. Update `messages.delivery_status` (as today).
2. Look up `broadcast_recipients` by `whatsapp_message_id`. Move the status forward only (`SENT → DELIVERED → READ`; `FAILED` can come at any point) and set `delivered_at` / `read_at`.
3. On `FAILED`, store `error_code` and `error_title` from `ParsedStatus.error_details`. Map known codes:
   - "user stopped marketing" → opt-out (§0.1)
   - per-user marketing frequency limit (`131049`) → `FAILED_FREQUENCY_CAP` (not retried, does not count against quality)
   - undeliverable / not on WhatsApp → `FAILED_UNDELIVERABLE`
   - anything else → `FAILED`

   Confirm all codes against Meta's current docs during implementation.
4. Also roll the counts up to the campaign (§A2) with a single `UPDATE … SET sent_count = sent_count + 1`-style statement, to avoid recounting rows.

## 0.5 Per-workspace configuration
New table `messaging_settings` (one row per organization, created with defaults on first read):

| Setting | Default | Used by |
|---|---|---|
| `timezone` | org/playbook timezone, else `Asia/Kolkata` | quiet hours, scheduling, reminder text |
| `quiet_hours_enabled` | **off** | Optional. Many businesses (restaurants, late-evening offers) need to message at night, so nothing is blocked by default. |
| `quiet_hours_start` / `quiet_hours_end` | 23:00–08:00 (only used when enabled) | When turned on, campaign and automation sends that fall inside are moved to the end of quiet hours. Meeting reminders can be marked "ignore quiet hours". A campaign can also override the workspace setting (§A1 step 4). |
| `send_rate_per_second` | 10 | broadcast throttle (capped by `BROADCAST_MAX_RATE_PER_SECOND`) |
| `daily_broadcast_cap` | 1000 | max campaign sends per local day. Keep it at or below the number's Meta messaging-limit tier. |
| `marketing_frequency_cap_count` / `_days` | 2 per 7 days | a lead skips a campaign if it already got this many campaign/automation MARKETING messages |
| `opt_out_keywords` | `["stop","unsubscribe","opt out","band karo"]` | §0.1 |
| `opt_out_confirmation_text` | "You've been unsubscribed from offers. Reply START to re-subscribe." | §0.1 |
| `opt_in_keywords` | `["start","subscribe"]` | clears a `KEYWORD` opt-out only |
| `test_recipients` | `[]` | phone numbers allowed for "Send test" |
| `default_reply_handling` | `AI` | §A4 |

Shown in **Settings → Messaging & compliance** (`channels:manage` to edit).

**Environment variables** (`core/config.py`, `.env.example`):

| Var | Default | Meaning |
|---|---|---|
| `BROADCASTS_ENABLED` | `false` | Feature flag. API returns 404 and the UI hides the tab when off. |
| `AUTOMATIONS_ENABLED` | `false` | Feature flag for Part B. |
| `SCHEDULER_TICK_SECONDS` | `30` | How often the worker looks for due campaigns and steps. |
| `BROADCAST_BATCH_SIZE` | `25` | Recipients sent per dispatch job. |
| `BROADCAST_MAX_RATE_PER_SECOND` | `40` | Hard ceiling for the per-workspace rate. |
| `AUTOMATION_MAX_STEPS` | `5` | Steps per sequence. |
| `CAMPAIGN_REPLY_ATTRIBUTION_HOURS` | `72` | A reply within this time after a send counts as "replied to campaign". |

## 0.6 Scheduler tick and worker fairness
- Add a lightweight scheduler to `BackgroundWorker.start()`: every `SCHEDULER_TICK_SECONDS` it runs `SchedulerService.tick()`, which:
  - moves `SCHEDULED` campaigns whose `scheduled_at <= now` to `SENDING` and enqueues `BROADCAST_DISPATCH`
  - for each `ACTIVE` enrollment with `next_run_at <= now`, enqueues `AUTOMATION_RUN_STEP` with `conversation_id` set (so it never runs at the same time as that conversation's inbound processing; the existing claim logic already guarantees this)
- **Safe with several workers:** each tick claims rows with `FOR UPDATE SKIP LOCKED` and sets `dispatch_job_id` / `step_job_id` in the same transaction, so two workers never enqueue the same work.
- **Fairness:** the worker runs one job at a time, so a long broadcast batch would delay AI replies. Batches are sized so one job takes ≤ ~3s (`BROADCAST_BATCH_SIZE / send_rate_per_second`). The dispatch job re-enqueues itself with a small delay, letting inbound jobs run in between. Making the worker truly concurrent (`WORKER_MAX_CONCURRENT_JOBS` exists but is unused) is a separate improvement and is not required here.

## 0.7 Permissions
Add to `rbac/service.py` (and the seed):

| Code | OWNER | ADMIN | MANAGER | AGENT |
|---|---|---|---|---|
| `campaigns:read` | ✓ | ✓ | ✓ | ✓ |
| `campaigns:write` (create/edit drafts, send test) | ✓ | ✓ | ✓ | — |
| `campaigns:send` (launch, schedule, pause, cancel) | ✓ | ✓ | — | — |
| `automations:read` | ✓ | ✓ | ✓ | ✓ |
| `automations:write` (create/edit/activate sequences, enroll/unenroll) | ✓ | ✓ | ✓ | — |
| `leads:import` (upload/link lists, confirm consent, run imports) | ✓ | ✓ | ✓ | — |

Update the RBAC table in `Product.md` §2.

## 0.8 Phone numbers unique per workspace (required before import)
Today `leads.whatsapp_phone` (and `leads.instagram_user_id`) are **unique across the whole database** (migration 001). The same customer can't be a lead in two workspaces. For example, a customer of two restaurants that both use LeadFlow would make the second restaurant's import fail. Import makes this common, so migration `017` changes it:
- Drop the global unique constraints. Add `UNIQUE (organization_id, whatsapp_phone)` and `UNIQUE (organization_id, instagram_user_id)`.
- Update every lookup that finds a lead by phone or IGSID (`LeadRepository`, the WhatsApp, Instagram and Twilio inbound handlers) to also filter by the organization resolved from the channel. Inbound handlers already resolve `org_id` from the channel first (`Design.md` §2.1), so this is mostly adding a `WHERE`.
- Store phones in one format: E.164 digits without `+` (e.g. `919876543210`). This matches what Meta sends in `wa_id`. A one-time backfill normalizes existing rows.

## 0.9 Custom fields on leads
Imported lists carry data LeadFlow has no column for (favourite dish, last visit, birthday, city, loyalty points). Add `leads.custom_fields JSON` (default `{}`) and a small per-workspace field registry `lead_custom_fields` (`key`, `label`, `type`: `TEXT` | `NUMBER` | `DATE` | `BOOLEAN`, `created_from_import_id`).
- They show on the lead detail and can be edited there.
- Audience filters (§A3) gain `custom_field_filters`, e.g. `{"key":"city","op":"eq","value":"Pune"}` or `{"key":"last_visit","op":"before","value":"2026-11-01"}`.
- Template variables (§0.2) gain a `CUSTOM_FIELD:<key>` source with a fallback.
- `DATE` fields power the `CUSTOM_DATE` follow-up trigger (birthday/anniversary offers, §B2).
- The AI context builder may include custom fields in the lead summary so the AI can use them in replies ("Your usual paneer tikka?"). This is an opt-in per field, off by default.

## 0.10 Media assets (food photos, offer posters, menu PDFs, short videos)
Restaurants and agencies get far more replies when an offer comes with a picture. So templates with a media header are in v1, for both campaigns and follow-up steps.

**Storage (no files on disk, same rule as the knowledge import):** new table `media_assets`
- `id`, `organization_id`, `kind` (`IMAGE` | `VIDEO` | `DOCUMENT`), `file_name`, `mime_type`, `size_bytes`, `sha256` (de-duplicates re-uploads), `width`/`height` (images)
- `data BYTEA`: the file itself, kept in Postgres
- `meta_media_id`, `meta_media_uploaded_at`, `whatsapp_channel_id`: cached Meta upload
- `created_by`, timestamps

Limits (config):
| Var | Default | Note |
|---|---|---|
| `MEDIA_MAX_IMAGE_MB` | 5 | JPEG/PNG only (Meta's limit for images) |
| `MEDIA_MAX_VIDEO_MB` | 16 | MP4 (H.264 + AAC) |
| `MEDIA_MAX_DOCUMENT_MB` | 10 | PDF only in v1 (menus, brochures, price lists) |
| `MEDIA_MAX_TOTAL_MB_PER_ORG` | 500 | Keeps the database from growing without limit. Shown as usage in the media library. |

Confirm the size and format limits against Meta's current docs when implementing.

**Sending:** before a campaign starts (at launch) or a step sends, the file is uploaded once to Meta (`POST /{phone-number-id}/media`) and the returned media id is cached. Meta keeps uploaded media for a limited time (about 30 days; confirm), so the id is refreshed when older than 25 days or when Meta returns a media error. Every recipient then gets the same media id, so there's one upload per campaign, not one per message. Pasted links are sent as `link` (must be public `https`). The wizard checks a link with a `HEAD` request and shows a preview.

**Creating templates with a media header** (Templates page composer): Meta requires an example file when the template is submitted. The composer uploads the chosen asset through Meta's Resumable Upload API (`POST /{app-id}/uploads` → upload → `header_handle`) and sends the handle as the header example (confirm the current flow). The example only helps Meta review the template. The actual image is chosen per campaign, so one "Weekend offer" template can be reused with a different poster each week.

**Media library:** a "Media" tab on the Templates page and a picker used by the wizard, composer and step editor:
- upload (drag and drop, with checks for type, size and image dimensions)
- grid of thumbnails with name, size and "used in N campaigns"
- delete (blocked while a scheduled or sending campaign uses the asset)
- the image is compressed in the browser before upload if it's over the limit (JPEG, max 1600px wide), so phone photos just work

**API** (`api/v1/media.py`, `campaigns:write`):
| Method | Path | Purpose |
|---|---|---|
| POST | `/media` | Multipart upload → asset |
| GET | `/media` | List (kind filter, paginated) with usage counts |
| GET | `/media/{id}/content` | Authenticated download for previews and thumbnails (`Cache-Control: private`) |
| DELETE | `/media/{id}` | Delete if unused |

**Inbox and history:** a sent message with a media header shows the thumbnail (or a file chip for PDFs) above the text. `messages.media_metadata` stores `{asset_id, kind, file_name}`.

**AI campaign assistant (§A1.1):** if the best template needs an image, the assistant says "This template needs a picture: pick one from your media library or upload a new one". It does not generate or choose images by itself in v1.

---

# PART C: Lead import with AI (Excel, CSV, documents, links)

## C1. What the user can bring
| Input | How it's read | Notes |
|---|---|---|
| `.xlsx` / `.csv` upload | Parsed as rows and columns (`openpyxl` for xlsx, the standard `csv` module with encoding and delimiter detection for csv) | First sheet by default. The user can pick another sheet. Old `.xls` asks the user to save as `.xlsx` (no extra dependency). |
| Google Sheets link | Converted to its CSV export URL (`/export?format=csv&gid=…`) and downloaded | Works when the sheet is shared as "Anyone with the link". Private sheets show "Make it viewable by link, or download it as Excel and upload". Reading private sheets through Google sign-in is a later addition (§6). |
| OneDrive / Dropbox / direct `.xlsx`/`.csv` link | Downloaded with `httpx` (size and time limits, `http(s)` only, no private/internal IPs) | Same parser as uploads. |
| `.docx` / `.pdf` / `.txt` upload, or a Google Docs link | Text extracted with the existing `python-docx` / `pypdf` code (`services/knowledge/document_import.py`). Tables inside Word files are read as rows. | **AI extracts the contacts** from free text or tables (e.g. a typed list "Rahul – 98xxxxxx10 – likes biryani"). |
| Pasted text | Same as a document | Quick lists from WhatsApp or notes. |

Limits (config): `LEAD_IMPORT_MAX_FILE_MB=10`, `LEAD_IMPORT_MAX_ROWS=10000`. Like the knowledge import, **the file is not stored on disk.** Parsed rows go into `contact_import_rows` and are deleted 30 days after the import finishes (`LEAD_IMPORT_ROW_RETENTION_DAYS=30`).

## C2. User flow (Leads → Import, or Campaigns → New campaign → "Import a list")
1. **Upload or paste a link.** The upload zone accepts drag-and-drop. The link input checks the URL as you type.
2. **AI reads the list.** About 3–10 seconds. A progress state says "Reading 1,240 rows…".
3. **Check the columns** (mapping screen). Each column from the file shows the AI's guess, which the user can change in a dropdown:
   `Customer Name → Name` · `Mobile No → WhatsApp number` · `Fav Dish → Custom field "Favourite dish" (text)` · `DOB → Custom field "Birthday" (date)` · `Visits → Custom field "Visit count" (number)` · `Remarks → Ignore`.
   It also shows the AI's notes, e.g. "Phone numbers have no country code; assuming +91 (India)" with a country selector, and "Column 'Category' looks like a segment; turn into tags? (Regular, New, VIP)".
4. **Check the rows** (validation preview): counts and a sample table:
   `1,240 rows · 1,180 ready · 25 invalid phone · 20 duplicates in file · 15 already in LeadFlow (update / skip)`.
   Invalid rows can be downloaded as a CSV to fix and re-upload.
5. **Consent and tags:**
   - A required checkbox: **"These people are my customers and agreed to receive WhatsApp messages from my business."** Stored with user and time.
   - Tags to add, prefilled with `import: <file name> <date>` plus any AI-suggested segment tags.
   - Lead temperature to set (default `UNCLASSIFIED`).
6. **Import:** runs as a background job (`LEAD_IMPORT_RUN`) and shows a progress bar. The result screen offers **"Create a campaign for these contacts"**, which opens the broadcast wizard with the import's tag already selected.

## C3. How the AI is used (and where it is not)
- **Column mapping (spreadsheets):** Gemini receives **only the header row and up to 20 sample rows**, not the whole file. It returns structured JSON (validated with Pydantic): for each column, the target (`name`, `first_name`, `last_name`, `whatsapp_phone`, `email`, `tag`, `custom_field`, `ignore`), the custom field type, a confidence score and a short reason. It also returns a guessed default country code and suggested segments. If AI is disabled or fails, a rule-based fallback matches common headers (`name`, `phone`, `mobile`, `whatsapp`, `contact`, `email`, Hindi/Hinglish variants such as `naam`) and the user maps the rest by hand.
- **Contact extraction (documents and free text):** Gemini receives the extracted text in chunks (≤ ~8k tokens each) and returns rows in the same structured shape. Every extracted phone must appear **literally** in the source text, or the row is dropped. This stops the AI from inventing numbers.
- **Not AI:** phone normalization and validation (country code, length, digits only) are deterministic, as are de-duplication, the database writes and the consent check. AI output never goes straight into the database without the user's review in steps 3–4.
- Token use is logged in `ai_runs` like other AI calls.

## C4. Data model (migration `018_contact_imports`)
**`contact_imports`**: `id`, `organization_id`, `source_type` (`FILE` | `URL` | `TEXT`), `file_name`, `source_url`, `file_kind` (`XLSX` | `CSV` | `DOCX` | `PDF` | `TXT` | `GSHEET` | `GDOC`), `status` (`PARSING` → `NEEDS_MAPPING` → `READY` → `IMPORTING` → `COMPLETED` | `FAILED` | `CANCELLED`), `column_mapping` JSON, `ai_suggestions` JSON, `default_country_code`, `duplicate_policy` (`SKIP` | `UPDATE_EMPTY_FIELDS` | `OVERWRITE`), `tags_to_apply` JSON, `consent_confirmed_by`, `consent_confirmed_at`, counts (`total_rows`, `valid_rows`, `invalid_rows`, `duplicate_rows`, `existing_rows`, `created_count`, `updated_count`), `error`, `created_by`, timestamps.

**`contact_import_rows`**: `id`, `import_id` (index), `row_number`, `raw` JSON, `normalized` JSON, `status` (`VALID` | `INVALID` | `DUPLICATE_IN_FILE` | `EXISTING_LEAD`), `errors` JSON, `lead_id` (after import).

**Lead additions:** `LeadSource.IMPORT` (no DB change, non-native enum), `leads.import_id` (nullable FK), plus the consent columns (§0.1) and `custom_fields` (§0.9).

Imported leads have **no conversation** until the first message. The broadcast dispatcher already creates one (§A5). Their window is closed, so only templates can reach them, and the UI says so.

## C5. API (`api/v1/lead_imports.py`, prefix `/leads/imports`, permission `leads:import`)
| Method | Path | Purpose |
|---|---|---|
| POST | `/leads/imports/file` | Multipart upload → `PARSING`, returns the import id |
| POST | `/leads/imports/url` | `{url}` → `PARSING` |
| POST | `/leads/imports/text` | `{text}` → `PARSING` |
| GET | `/leads/imports/{id}` | Status, AI suggestions, mapping, counts |
| PUT | `/leads/imports/{id}/mapping` | Save the user's mapping and country → re-validate rows → `READY` |
| GET | `/leads/imports/{id}/rows` | Paginated preview, filter by status. `?format=csv&status=INVALID` downloads the invalid rows. |
| POST | `/leads/imports/{id}/run` | `{consent_confirmed: true, tags, duplicate_policy, temperature}` → `IMPORTING` |
| POST | `/leads/imports/{id}/cancel` | Cancel before or during import |
| GET | `/leads/imports` | History (who imported what, when, results) |

Parsing (`LEAD_IMPORT_PARSE`) and importing (`LEAD_IMPORT_RUN`) are background jobs. Importing writes in batches of 500 inside a transaction per batch, so a 10,000-row file does not block the worker for long.

## C6. Frontend
- **Leads page:** an "Import" button next to the filters opens `/dashboard/leads/import` (a full page; the mapping table is too wide for a dialog).
- Components in `components/leads/import/*`: `source-step.tsx` (dropzone + link + paste tabs), `mapping-step.tsx` (one row per file column: sample values, AI badge with confidence, target select, type select for custom fields), `review-step.tsx` (count chips, sample table, download invalid rows), `consent-step.tsx`, `result.tsx` (with "Create campaign for these contacts").
- **Import history** on the same page, listing past imports with counts and who ran them.
- **Lead detail:** shows custom fields, the source "Imported from <file>", and consent info.

---

# PART A: Broadcast campaigns

## A1. User flow
1. **Campaigns → Broadcasts → New campaign** opens a 4-step wizard (draft is saved at every step).
2. **Audience:** pick filters (including custom fields and import tags) and see the live count, a sample of 10 leads, and an excluded breakdown ("312 match · 41 opted out · 18 frequency-capped · 6 no WhatsApp number"). Or start from **"Import a list"** (Part C), and the audience is that import.
3. **Message:** pick an APPROVED template, map its variables, and, if the template has a media header, **pick the photo, video or PDF** (from the media library, a new upload, or a public link). See a live WhatsApp-style preview with the image, rendered for a real sample lead. "Send test" sends it to `test_recipients`.
4. **Schedule & settings:** send now or at a date/time (org timezone), reply handling (AI / human / AI then human), an optional per-campaign rate below the workspace rate, and **quiet hours: use workspace setting / ignore for this campaign** (only shown when the workspace has quiet hours turned on).
5. **Review & launch:** a summary showing the template category (MARKETING is charged per message by Meta), recipient count, estimated duration at the chosen rate, and whether it will hit the daily cap. Launching requires `campaigns:send` and a typed confirmation for audiences over 500.
6. **Campaign detail page:** a live progress bar, funnel, failures by reason, recipient table, and Pause / Resume / Cancel.

### A1.1 AI campaign assistant ("describe it, AI sets it up")
At the top of the wizard there's a text box: **"What do you want to send, and to whom?"** For example:
> "Send our weekend buffet offer to regulars in Pune who haven't visited in a month, Saturday 11 AM."

Gemini receives the request, the workspace's field list (standard fields, tags, custom fields and their types; **no lead data**), the APPROVED templates (name, category, body), and the business profile from the playbook. It returns structured JSON that **fills in the wizard**, and the user reviews every step before launch:
- **Audience:** an `audience_filter` (e.g. tag `Regular` + `city = Pune` + `last_visit before today−30d`), with the live count shown as usual.
- **Message:** the best-matching APPROVED template and its variable mapping. If none fits, a **draft new template** (category, body with `{{1}}` variables, optional buttons) that the user can edit and submit to Meta from the wizard, using the existing `/integrations/meta/templates` create endpoint. The campaign waits in `DRAFT` with "Waiting for template approval" (Meta approval usually takes minutes, sometimes up to 24h). The Templates page shows the status, and the wizard picks the template up when it's APPROVED.
- **Schedule:** the parsed date/time in the org timezone.
- **Explanation:** one or two lines on what it chose and why. Anything it couldn't map is listed ("No 'city' field found; add it via import or remove that condition").

The assistant **never launches** a campaign. Launch is always a person with `campaigns:send`. If AI is off, the wizard works the same without the text box.

**Restaurant-ready template starters** in the template composer (drafts the user edits, then submits to Meta): weekend offer, new menu, festival special, birthday treat, "we miss you", table-booking reminder, and "today's menu" (PDF header). Each has suggested variables (`{{1}}` name, `{{2}}` offer, `{{3}}` valid till). The offer starters come with an **image header** by default, because a food photo or poster gets more replies than text alone.

## A2. Data model (migration `019_broadcast_campaigns`)

**`broadcast_campaigns`**
- `id`, `organization_id` (FK, index), `name`, `description`
- `status`: `DRAFT` → `SCHEDULED` → `SENDING` ⇄ `PAUSED` → `COMPLETED` | `CANCELLED` | `FAILED`
- `channel` (`WHATSAPP`), `whatsapp_channel_id` (FK `whatsapp_channels`, nullable = default channel)
- `audience_filter` JSON (§A3), `template_snapshot` JSON, `variable_mapping` JSON, `header_media` JSON (§0.2, §0.10)
- `reply_handling`: `AI` | `HUMAN` | `AI_THEN_HUMAN`
- `send_rate_per_second` (nullable = workspace default), `scheduled_at`, `started_at`, `completed_at`, `paused_reason`
- Counts: `total_recipients`, `skipped_count`, `sent_count`, `delivered_count`, `read_count`, `replied_count`, `failed_count`
- `dispatch_job_id` (nullable), `created_by`, `launched_by`, timestamps

**`broadcast_recipients`**: this table is also the send queue
- `id`, `campaign_id` (FK, index), `organization_id`, `lead_id` (FK), `conversation_id` (nullable until sent)
- `phone` (snapshot), `variables` JSON (resolved at launch, so the preview matches what is sent)
- `status`: `PENDING` | `SKIPPED` | `SENDING` | `SENT` | `DELIVERED` | `READ` | `FAILED` | `FAILED_FREQUENCY_CAP` | `FAILED_UNDELIVERABLE`
- `skip_reason` (`OPTED_OUT`, `FREQUENCY_CAP`, `NO_PHONE`, `TERMINAL_STATUS`, `TEMPLATE_INVALID`, `DUPLICATE_PHONE`)
- `whatsapp_message_id` (unique, nullable), `message_id` (FK `messages`, nullable)
- `sent_at`, `delivered_at`, `read_at`, `replied_at`, `error_code`, `error_title`, `attempts`
- Unique `(campaign_id, lead_id)`. Index `(campaign_id, status)`.

## A3. Audience builder
`audience_filter` JSON, built with SQLAlchemy in `services/broadcasts/audience.py`:
```json
{
  "tags_any": ["uuid", "..."], "tags_all": [], "tags_none": [],
  "temperatures": ["HOT", "WARM"],
  "statuses": ["QUALIFIED", "FOLLOW_UP_REQUIRED"],
  "sources": ["META_AD", "ORGANIC_WHATSAPP"],
  "last_contact_before": "2026-11-30T00:00:00+05:30",
  "last_contact_after": null,
  "assigned_agent_ids": [],
  "include_human_active": false,
  "import_ids": [],
  "custom_field_filters": [
    {"key": "city", "op": "eq", "value": "Pune"},
    {"key": "last_visit", "op": "before_days_ago", "value": 30}
  ]
}
```
Custom-field operators by type: TEXT `eq`/`contains`/`is_empty`; NUMBER `eq`/`gt`/`lt`; DATE `before`/`after`/`before_days_ago`/`within_next_days`; BOOLEAN `is`.
Always applied, and not editable: same organization, `whatsapp_phone IS NOT NULL`, not opted out (for MARKETING templates), status not in `SPAM`/`LOST`/`CONVERTED` (CONVERTED can be enabled), and one recipient per phone.

**The audience is frozen at launch:** `broadcast_recipients` rows are inserted in one `INSERT … SELECT`, with variables resolved. Leads that match later are not added. Leads that opt out after launch are re-checked at send time and skipped.

## A4. Reply handling
When a recipient replies, the inbound handler sees an outbound `CAMPAIGN` message within `CAMPAIGN_REPLY_ATTRIBUTION_HOURS`:
- marks the recipient `replied_at` and increments `replied_count`
- applies the campaign's `reply_handling`:
  - `AI`: normal AI flow (the playbook answers). The AI context gets one line: "This lead is replying to campaign '<name>' which said: <rendered text>", so it knows what they are responding to.
  - `HUMAN`: set the conversation to `HUMAN_ACTIVE` and leave it unassigned (shows in the inbox's human filter). No AI reply.
  - `AI_THEN_HUMAN`: AI replies normally, and the lead is tagged `campaign-reply` for follow-up.

## A5. Sending: `BROADCAST_DISPATCH` job
```
load campaign (must be SENDING) → stop if PAUSED/CANCELLED
if the template has a media header: ensure a fresh Meta media id (§0.10), uploading once if needed; on failure pause with "media upload failed"
check today's sends < daily_broadcast_cap  → else reschedule for next local midnight, paused_reason="daily cap"
if quiet hours enabled (workspace) and not ignored (campaign) and now is inside them
                                            → reschedule for quiet_hours_end
claim up to BATCH_SIZE PENDING recipients (FOR UPDATE SKIP LOCKED, set SENDING)
for each (sleep 1/rate between sends):
    re-check lead: opted out / terminal status → SKIPPED
    get or create the conversation (channel WHATSAPP)
    WhatsAppClient.send_template_message(components=build_components(...))
    on success: Message(origin=CAMPAIGN, sender=AUTOMATION, type=TEMPLATE, content=render_preview)
                recipient SENT, sent_at, whatsapp_message_id
    on Meta error: map code (§0.4); template paused/disabled error → pause the whole campaign
    on network/5xx: back to PENDING, attempts+1 (give up after 3 → FAILED)
commit counts
if PENDING remain → re-enqueue BROADCAST_DISPATCH (delay ~1s) else → COMPLETED
```
- **Auto-pause safety:** if more than 20% of the last 50 sends failed (excluding frequency cap), pause with `paused_reason="High failure rate"` and show a banner. Low quality ratings or blocks on the number usually look like this.
- **Idempotency:** a recipient is only sent from the `SENDING` state, set in the claim transaction. A crash leaves rows in `SENDING`. On resume, rows in `SENDING` older than 5 minutes **without** a `whatsapp_message_id` go back to `PENDING`, and rows with one go to `SENT`.

## A6. API (`api/v1/broadcasts.py`, prefix `/broadcasts`)
| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET | `/broadcasts` | campaigns:read | List with status/count filters |
| POST | `/broadcasts` | campaigns:write | Create draft |
| GET / PUT / DELETE | `/broadcasts/{id}` | read / write / write | Detail, edit draft, delete draft |
| POST | `/broadcasts/audience/preview` | campaigns:write | `{filter}` → count, sample, excluded breakdown |
| POST | `/broadcasts/{id}/preview-message` | campaigns:write | Rendered text for a given or sample lead |
| POST | `/broadcasts/{id}/test` | campaigns:write | Send to `test_recipients` (not counted, not stored as recipients) |
| POST | `/broadcasts/{id}/launch` | campaigns:send | `{scheduled_at?}`: validates, freezes audience, SCHEDULED/SENDING |
| POST | `/broadcasts/{id}/pause` / `resume` / `cancel` | campaigns:send | State changes |
| GET | `/broadcasts/{id}/recipients` | campaigns:read | Paginated, filter by status |
| GET | `/broadcasts/{id}/stats` | campaigns:read | Funnel + failures by code + outcomes (qualified / meeting booked within attribution window) |
| POST | `/broadcasts/assist` | campaigns:write | `{prompt}` → suggested audience filter, template + mapping or a template draft, schedule, explanation (§A1.1). Nothing is saved. |

`/campaigns` (ad attribution) stays unchanged.

## A7. Frontend
Follows `Design.md` §6: shadcn primitives, React Query hooks, `Geist Mono` for phone numbers, IDs and counts. Multi-field dialogs use `max-h-[85vh]` with pinned header and footer.

- `constants/index.ts`: add `BROADCASTS` endpoints. `types/api.ts`: add `BroadcastCampaign`, `BroadcastRecipient`, `AudienceFilter`, `VariableMapping`, `BroadcastStats`.
- `hooks/use-broadcasts.ts`: list, detail, create/update, audience preview (debounced 400ms), test, launch, pause/resume/cancel, recipients, stats. Detail and stats poll every 5s while `SENDING`.
- `/dashboard/campaigns/page.tsx` → `Tabs`: **Broadcasts** (default) | **Ad attribution** (today's page, moved unchanged into `components/campaigns/attribution-table.tsx`).
- `/dashboard/campaigns/new` and `/dashboard/campaigns/[id]/edit`: the wizard (`components/broadcasts/wizard/*`): `audience-step.tsx`, `message-step.tsx` (template picker reuses the Templates page cards; media picker for templates with a media header; WhatsApp-style preview bubble showing the image, video poster frame or PDF chip), `schedule-step.tsx`, `review-step.tsx`.
- `/dashboard/campaigns/[id]`: KPI cards (Targeted, Sent, Delivered, Read, Replied, Failed), a funnel bar, failure reasons, a recipient `Table` with a status filter, each row linking to the inbox conversation.
- Empty state when no WhatsApp channel is connected or no APPROVED template exists, with links to Settings and Templates.
- `components/broadcasts/assistant-box.tsx`: the "Describe your campaign" box at the top of the wizard (brand logo icon, like the Copilot launcher). It fills the steps and highlights what the AI chose, and each AI-filled field has an "AI" badge until the user touches it.
- Templates page: a "Start from an example" menu with the restaurant and agency starters (§A1.1).
- Inbox: the origin label on campaign messages (§0.3).

---

# PART B: Follow-up sequences

## B1. Concepts
- **Sequence:** a trigger, an ordered list of steps (1–5), exit rules and an on/off switch. Example: "No-reply nudge".
- **Step:** wait a set time, then send a message. Each step has:
  - `delay` (minutes/hours/days after the previous step or the trigger; for meeting reminders, *before* the meeting)
  - `message`: one of
    - `TEXT`: free text with the same variables. Only allowed while the 24h/72h window is open.
    - `TEMPLATE`: approved template + variable mapping + header media if the template needs it (WhatsApp only). For example, a birthday treat with a cake photo, or a meeting reminder with a PDF agenda.
    - `TEXT_OR_TEMPLATE`: send text if the window is open, otherwise the template **(recommended default)**
  - `skip_if_window_closed` (for TEXT): skip the step instead of failing it
- **Enrollment:** one lead going through one sequence. It tracks the current step and when the next one is due.

This covers the roadmap's examples:
| Roadmap example | As a sequence |
|---|---|
| "Inactive 12h → nudge" + "No reply 24h → follow-up template" | Trigger `NO_REPLY`. Step 1: +12h, `TEXT_OR_TEMPLATE` (window still open, so it sends text). Step 2: +24h, `TEMPLATE` (window likely closed). |
| "Meeting booked → reminder 1h before" | Trigger `MEETING_BOOKED`. Step 1: −24h `TEMPLATE` (optional). Step 2: −1h `TEMPLATE` with `MEETING_TIME` + `MEETING_LINK`. |
| Restaurant: birthday treat | Trigger `CUSTOM_DATE` on field `birthday`, yearly, at 11:00 on the day. Step 1: `TEMPLATE` "Happy birthday {{1}}! Dessert on us this week 🎂". |
| Restaurant: "We miss you" | Trigger `CUSTOM_DATE` on field `last_visit`, +30 days, at 12:00. Step 1: `TEMPLATE` with an offer. Exits if `last_visit` changes (they came back). |

## B2. Triggers (v1)
| Trigger | Enrolls when | Notes |
|---|---|---|
| `NO_REPLY` | We send a message (AI, human or automation) and the lead has not replied after it | Re-armed on every outbound: the existing enrollment's timer restarts, and a second one is never created. An AI reply that ends the conversation ("Thanks, talk soon!") still counts. Use `exit` rules to exclude statuses. |
| `MEETING_BOOKED` | A `LeadMeeting` is created (AI or human) | Steps are relative to `meeting.start_time`. Steps already in the past are skipped. Rescheduling recalculates; cancelling exits. |
| `STATUS_CHANGED` | Lead status changes to one of the chosen statuses (e.g. `QUALIFIED`, `FOLLOW_UP_REQUIRED`) | Hook in `status_machine` / `lead_repo.update_status`. |
| `MANUAL` | An agent clicks "Add to sequence" on a lead | For one-off nurturing. |
| `CUSTOM_DATE` | A lead's DATE custom field (§0.9) reaches a point: on the date, N days before/after, optionally **every year** (birthday, anniversary) | Checked by the scheduler tick once per hour. It enrolls leads whose date matches today in the workspace timezone, with `trigger_config = {"field":"birthday","offset_days":0,"send_at":"11:00","yearly":true}`. Yearly dates ignore the year. Unique key `(sequence_id, lead_id, occurrence_date)` stops duplicates. Template steps only, because the window is usually closed. |

Later (not v1): `TAG_ADDED`, `CAMPAIGN_REPLIED`, `CAMPAIGN_NO_REPLY` (to connect Part A and Part B).

**Entry filters** (optional per sequence): channel, temperatures, sources, tags. They use the same filter shape as §A3.

## B3. Exit rules (when an enrollment is cancelled)
| Rule | Default | Reason stored |
|---|---|---|
| Lead sends any message | **on** (off by default for meeting reminders) | `LEAD_REPLIED` |
| Conversation goes `HUMAN_ACTIVE` | on | `HUMAN_TOOK_OVER` |
| Lead status becomes CONVERTED / LOST / SPAM | always | `TERMINAL_STATUS` |
| Lead opts out | always for MARKETING steps | `OPTED_OUT` |
| Meeting cancelled | always for `MEETING_BOOKED` | `MEETING_CANCELLED` |
| Sequence turned off | always (pending steps stop, history kept) | `SEQUENCE_DISABLED` |
| Lead books a meeting | optional (useful for no-reply sequences) | `MEETING_BOOKED` |
| The trigger date field changes (e.g. `last_visit` updated by a new import) | always for `CUSTOM_DATE` | `TRIGGER_DATE_CHANGED` |

**Cancel on reply is enforced in two places,** following the same pattern as the human-handoff race guard in `Design.md` §2.2:
1. **On receipt:** the inbound handlers (`handle_whatsapp_message_job`, `handle_instagram_message_job`, Twilio) call `AutomationService.on_inbound(lead, conv)` right after storing the message. It cancels `ACTIVE` enrollments whose rule says so, in the same transaction.
2. **Before sending:** `AUTOMATION_RUN_STEP` reloads the enrollment and conversation and checks `conv.last_customer_message_at > enrollment.armed_at`. If true, it cancels without sending. Step jobs carry `conversation_id`, so they never run at the same time as that conversation's inbound job.

## B4. Data model (migration `020_automation_sequences`)
**`automation_sequences`**: `id`, `organization_id`, `name`, `description`, `is_active`, `trigger_type`, `trigger_config` JSON (e.g. `{"statuses":["QUALIFIED"]}`), `entry_filter` JSON, `exit_rules` JSON, `channels` (`["WHATSAPP","INSTAGRAM"]`), `ignore_quiet_hours` (meeting reminders), `created_by`, timestamps. Stats: `enrolled_count`, `completed_count`, `cancelled_count`, `replied_count`.

**`automation_steps`**: `id`, `sequence_id`, `position`, `delay_minutes` (negative = before the meeting), `message_kind`, `text_body`, `template_snapshot` JSON, `variable_mapping` JSON, `header_media` JSON, `skip_if_window_closed`.

**`automation_enrollments`**: `id`, `organization_id`, `sequence_id`, `lead_id`, `conversation_id`, `meeting_id` (nullable), `occurrence_date` (nullable, CUSTOM_DATE only), `status` (`ACTIVE` | `COMPLETED` | `CANCELLED` | `FAILED`), `current_position`, `armed_at`, `next_run_at` (indexed with status), `step_job_id`, `cancel_reason`, `last_error`, `history` JSON (append-only list: `{position, at, outcome: SENT|SKIPPED|FAILED, message_id, reason}`), timestamps.
- Partial unique index: one `ACTIVE` enrollment per `(sequence_id, lead_id)`, and per `(sequence_id, meeting_id)` for meeting sequences.

Drop `followup_jobs`, and remove `FollowupJob`, `FollowUpService` and `JobType.SEND_FOLLOWUP`.

## B5. Running a step: `AUTOMATION_RUN_STEP`
```
load enrollment (ACTIVE, matches step_job_id) else no-op
guards: sequence active · lead not terminal · not opted out (MARKETING) · no reply since armed_at
        · conversation not HUMAN_ACTIVE (if that exit rule is on) → else cancel with reason
quiet hours (only if enabled for the workspace, and the sequence doesn't ignore them) → move next_run_at, exit
window = MessagingPolicyService.is_within_service_window(conv.customer_service_window_expires_at)
choose message:
    TEXT             → window open ? send text : (skip_if_window_closed ? SKIPPED : FAILED "window closed")
    TEMPLATE         → WhatsApp only; send template
    TEXT_OR_TEMPLATE → window open ? text : template
Instagram: TEXT only, window only (no templates exist on Instagram) → otherwise SKIPPED
send via WhatsAppClient / InstagramClient → Message(origin=AUTOMATION, origin_id=enrollment.id, sender=AUTOMATION)
append history, advance: next step → next_run_at = now + delay (or meeting.start + delay); none → COMPLETED
```
An automation send does **not** re-arm a `NO_REPLY` enrollment for the same sequence (otherwise it would loop forever). It does re-arm *other* `NO_REPLY` sequences only if their entry rules allow it. The default is no.

**Validation when saving a sequence** (to catch mistakes early):
- A `TEXT` step whose total delay from the trigger is over 24h on a `NO_REPLY` sequence shows a warning ("the window will usually be closed; use Text or template").
- Instagram-only sequences cannot have `TEMPLATE` steps.
- `MEETING_BOOKED` steps must have negative delays (before the meeting) or be marked "after meeting".
- Template steps must be APPROVED, and MARKETING templates show the opt-out and frequency-cap note.

## B6. API (`api/v1/automations.py`, prefix `/automations`)
| Method | Path | Permission |
|---|---|---|
| GET / POST | `/automations` | read / write |
| GET / PUT / DELETE | `/automations/{id}` | read / write / write (delete only if no active enrollments, otherwise turn it off) |
| POST | `/automations/{id}/activate` · `/deactivate` | write |
| POST | `/automations/{id}/validate` | write (returns warnings from §B5) |
| GET | `/automations/{id}/enrollments` | read (filter by status) |
| POST | `/automations/{id}/enroll` | write (`{lead_ids}`, MANUAL trigger only) |
| POST | `/automations/enrollments/{id}/cancel` | write |
| GET | `/leads/{id}/automations` | leads:read (active and past enrollments for the lead panel) |

**Built-in starter templates** (created turned off for new workspaces, so owners only edit text): "No-reply nudge (12h + 24h)", "Meeting reminder (24h + 1h)", "Qualified lead follow-up".

## B7. Frontend
- New sidebar item **Automations** (`Workflow` icon) after Campaigns. Route `/dashboard/automations`.
- **List page:** a card per sequence with the trigger, step summary ("+12h text → +24h template"), on/off `Switch`, and counts (active, completed, replied, cancelled).
- **Editor** (`/dashboard/automations/[id]`):
  - Trigger card (type + config + entry filters)
  - Vertical step timeline (add/reorder/remove, delay input with unit select, message kind segmented control, text editor with variable chips, template picker with mapping, and the same preview bubble as campaigns)
  - Exit rules checklist
  - Validation warnings shown inline. Save as draft, then Activate.
- **Enrollments tab:** a table of lead, status, current step, next run (relative time), cancel reason, and a link to the conversation.
- **Lead detail modal:** an "Automations" section listing active enrollments (with Cancel) and an "Add to sequence" button (MANUAL sequences).
- **Inbox:** the origin label (§0.3), and on the conversation header a small "Next follow-up in 3h" badge with a cancel option.

---

## 2. Testing
Backend unit tests (`backend/tests/unit`):
- audience builder: every filter (including custom fields and import ids), the always-on exclusions, one recipient per phone
- template renderer: variable fallbacks (including `CUSTOM_FIELD`), component payload shape (including image/video/document headers by `id` and by `link`, with the document `filename`), preview text
- media assets: type/size checks, sha256 de-duplication, Meta media-id refresh after 25 days and on media errors, delete blocked while in use, per-org storage cap
- opt-out keyword matching (case, whitespace, Hinglish), opt-in clearing only `KEYWORD`
- step runner: window open/closed × each message kind × WhatsApp/Instagram; quiet hours **off by default** (nothing delayed), and when on, shifting across midnight in `Asia/Kolkata`
- `CUSTOM_DATE` trigger: yearly birthday matching (including 29 Feb), +30-day offsets, timezone day boundary, no double enrollment for the same occurrence
- cancel-on-reply race: inbound arrives between scheduling and sending → no send
- status webhook: forward-only transitions, error-code mapping, campaign counts
- lead import:
  - phone normalization (`98765 43210`, `+91-98765-43210`, `09876543210`, numbers stored as Excel floats like `9.87654321E9`)
  - CSV encodings (UTF-8 with BOM, Windows-1252) and `;` delimiters
  - de-duplication in the file and against existing leads under each duplicate policy
  - the rule-based column fallback
  - AI extraction drops any phone not present in the source text
- per-workspace phone uniqueness: the same number can be a lead in two workspaces, and inbound messages resolve to the right one

Integration tests (`backend/tests/integration`, `WhatsAppClient` mock mode, Gemini mocked):
- launch → dispatch batches → COMPLETED. Pause mid-way, resume, cancel.
- crash recovery: recipients stuck in `SENDING`
- daily cap reschedules to the next local day
- `NO_REPLY` sequence: outbound → +12h text → +24h template → COMPLETED; and a reply at +13h cancels step 2
- meeting reminder: booked → reschedule → cancel
- import `.xlsx` (restaurant-style sheet with Name / Mobile / Fav Dish / DOB) → mapping → run → "create campaign for these contacts" → send to the import tag
- import from a public Google Sheets link and from a `.docx` with a contact table
- campaign with an image header: one Meta media upload per campaign, all recipients get the same media id; an expired media id is re-uploaded and the send retried
- AI campaign assistant: a prompt → valid filter + template choice; an unknown field is reported, not invented

Manual check before turning on in production: a real WABA test number, an approved UTILITY template, a 3-lead campaign, an approved MARKETING template with an **image header** (submitted from the composer), STOP from a real phone, and a 20-row import of staff numbers.

## 3. Rollout
1. Ship Part 0 with all feature flags off (opt-out works for everyone immediately, and phone uniqueness moves to per workspace). Run the phone-normalization backfill and check for collisions before adding the new unique index.
2. Turn on `LEAD_IMPORT_ENABLED` and `BROADCASTS_ENABLED` for one internal workspace. Import staff numbers, send a UTILITY template, then a small MARKETING send.
3. Pilot with **one restaurant client and one agency client**: an imported list of ≤ 200 contacts, one offer campaign each. Watch the number's quality rating and messaging-limit tier in Meta Business Manager for a week.
4. Turn on `AUTOMATIONS_ENABLED`, starting with meeting reminders and birthday offers (lowest risk), then no-reply nudges and "we miss you".
5. Update the docs:
   - `Product.md`: §2 permissions, §3 new capabilities (import, broadcasts, automations, AI campaign assistant), §4 navigation
   - `Design.md`: §3 migrations 017–020, §4 API inventory, §5 env vars
   - `docs/DATABASE_SCHEMA.md`

New env var for Part C: `LEAD_IMPORT_ENABLED` (default `false`), alongside the limits in §C1.

## 4. Milestones
| # | Scope | Effort |
|---|---|---|
| M1 | Part 0: migration 017 (opt-out + consent columns, per-workspace phone uniqueness + backfill, custom fields, `media_assets`), media upload API + Meta media-id cache, template renderer, message origin, status/error tracking, `messaging_settings` + Settings card (quiet hours off by default), permissions, scheduler tick | 4 days |
| M2 | Lead import backend: migration 018, parsers (xlsx/csv/docx/pdf/text/links), AI column mapping + extraction with fallback, validation, import job, API | 3 days |
| M3 | Lead import UI: import page (source, mapping, review, consent, result), history, custom fields on lead detail | 2 days |
| M4 | Broadcast backend: migration 019, audience builder (incl. custom fields), API, dispatch job, reply attribution, AI campaign assistant endpoint | 3–4 days |
| M5 | Broadcast UI: tabs, wizard with assistant box and media picker, detail page, template starters (restaurant + agency, with image headers), template composer media header (Resumable Upload example), media library tab, inbox thumbnails | 4 days |
| M6 | Automation backend: migration 020, triggers incl. `CUSTOM_DATE`, step runner, exit rules, API, starter sequences (incl. birthday and "we miss you"), remove old follow-up code | 4 days |
| M7 | Automation UI: list, editor, enrollments, lead panel, inbox badge | 3 days |
| M8 | Tests, staging run with a real number, pilot with one restaurant + one agency, docs updates | 2–3 days |

Total: about 24–26 working days.

## 5. Risks
| Risk | Mitigation |
|---|---|
| Marketing sends hurt the number's quality rating or get it restricted | Opt-out from day one, frequency cap, daily cap, auto-pause on high failure rate, feature flags, small first sends. Quiet hours stay available as an option. |
| **Imported lists include people who never agreed to hear from the business** (bought or old lists). These cause blocks and reports, the biggest threat to the number. | Required consent checkbox with audit (who and when). Import tag on every lead, so a bad list can be found and removed. Auto-pause on high failure or block rates. A first campaign to a new import is limited to 250 recipients until the previous send's failure rate is healthy. The UI explains the rule in plain words. |
| AI maps a column wrongly (e.g. puts the order number in the phone field) | The user reviews the mapping and a row preview before import. Phone validation is deterministic. Invalid rows are shown, never imported. |
| AI invents data while extracting from documents | Each phone must appear literally in the source text. Rows are reviewed before import. |
| Customer data sent to the AI | Spreadsheets: only headers + 20 sample rows. Documents: only the extracted text needed. The AI campaign assistant gets field names, not lead data. All calls are logged in `ai_runs`. |
| Changing phone uniqueness breaks inbound routing | Every lookup is scoped by the org resolved from the channel. Tests cover the same number in two workspaces. Backfill and collision check before the index change. |
| Broadcast batches delay AI replies (single worker loop) | Short batches (≤ ~3s), self re-enqueue between batches. Imports write in 500-row batches. Real concurrency later. |
| Follow-up sent right after the lead replied | Cancelled on receipt, re-checked before send, step jobs serialized with the conversation |
| Template changed or paused by Meta after the campaign was set up | Re-check at launch. Pause the campaign on template errors. Snapshot shows what was approved. |
| Media header fails (Meta media id expired, link no longer public, file rejected) | Upload once per campaign and refresh ids after 25 days or on error. Links are checked at launch. The campaign pauses with a clear reason instead of sending without the image. |
| Images make the database grow | Size limits per type, sha256 de-duplication, per-org storage cap shown in the media library, unused assets can be deleted |
| Duplicate sends after a crash | State-based claiming (`SENDING`), recovery by `whatsapp_message_id` presence |
| Instagram users expect the same features | The UI states clearly that Instagram has no broadcasts and follow-ups only within 24h (Meta policy). Imports create WhatsApp leads only. |

## 6. Out of scope for this phase
- Dynamic URL buttons in templates (v1.1)
- A different image per recipient (personalised posters) and AI-generated images. v1 sends the same media to everyone in a campaign or step.
- Audio headers and stickers
- A/B testing variants, send-time optimisation
- Twilio as a broadcast provider (Meta Cloud API only)
- Instagram broadcasts and Instagram imports (not allowed by Meta, and IGSIDs can't be imported)
- AI-written follow-up text (a possible `AI_NUDGE` step kind later: Gemini writes a short in-window nudge from the conversation)
- Reading **private** Google Sheets/Docs through Google sign-in (needs a Drive scope on the existing Google connection). v1 supports public-link sheets and file uploads.
- Live sync with a POS or Google Sheet (re-import on a schedule). v1 imports are one-time, and re-importing the same sheet updates existing leads.
- Old `.xls` files (users save as `.xlsx`)

## 7. Open questions for the owner
1. **Reply handling default:** should replies to campaigns go to the AI (default here) or straight to a human?
2. **Who can launch:** is `campaigns:send` for OWNER/ADMIN only correct, or should MANAGER launch too? Same question for `leads:import` (planned: OWNER/ADMIN/MANAGER).
3. ~~**Media templates**~~ **Decided:** image, video and PDF headers are in v1 (§0.10).
4. **Default caps:** are 10 msgs/sec, 1,000/day and 2 marketing messages per lead per 7 days sensible starting values?
5. **Converted leads:** exclude CONVERTED leads from campaigns by default (as planned), or include them? For restaurants, past customers *are* the audience, so imported leads start as `NEW`, not `CONVERTED`.
6. **First-send limit for new imports:** is capping the first campaign to a fresh import at 250 recipients acceptable, or should owners be able to override it?
