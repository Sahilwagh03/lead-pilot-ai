# Production Implementation Plan: Real-Time Notification Service & PWA Web Push

> **Scope:** End-to-end, multi-tenant notification architecture for **LeadFlow AI / LeadPilot** spanning PostgreSQL persistence, real-time in-app Server-Sent Events (SSE), background Web Push delivery (VAPID), and Progressive Web App (PWA) installability.
>
> **Design Principle:** Zero new infrastructure required—built natively on the existing **FastAPI + PostgreSQL + `BackgroundJob` worker** (`docker-compose.yml`) and **Next.js 16 + TanStack Query + Sonner** frontend.

---

## 1. High-Level Architecture

The system uses a **3-tier delivery pipeline** so users receive instant updates when the app is open, background OS alerts when the app/PWA is closed, and a durable audit trail in the Notification Center:

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         Domain Event Triggers                           │
│  Lead Handoff │ New/Qualified Lead │ Inbound Msg │ Meeting │ Broadcast  │
└────────────────────────────────────┬────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                  NotificationService.emit(session, event)               │
│  1. Resolve target recipients (assigned agent / org admins & managers)  │
│  2. Check notification_preferences (in_app, push, muted_types, quiet)   │
│  3. Deduplicate / coalesce burst events (optional dedup_key)            │
│  4. INSERT into `notifications` table (durable source of truth)         │
│  5. PG `NOTIFY notification_events` (cross-process pub/sub for SSE)     │
│  6. Enqueue `JobType.DISPATCH_WEB_PUSH` in `background_jobs`            │
└──────────────┬────────────────────────────────────────┬─────────────────┘
               │ (PG LISTEN/NOTIFY)                     │ (Worker Claim)
               ▼                                        ▼
┌──────────────────────────────┐       ┌──────────────────────────────────┐
│  FastAPI SSE Endpoint        │       │  BackgroundWorker (`worker.py`)  │
│  GET /notifications/stream   │       │  `DISPATCH_WEB_PUSH` handler     │
│  • Auth via short-lived      │       │  • `pywebpush` + VAPID keys      │
│    stream ticket             │       │  • Auto-deactivates 404 / 410    │
│  • `Last-Event-ID` catch-up  │       │    expired subscriptions         │
│  • 25s `: keepalive`         │       │  • Retries transient 5xx/429     │
└──────────────┬───────────────┘       └────────────────┬─────────────────┘
               │ (EventSource)                          │ (Push Service)
               ▼                                        ▼
┌──────────────────────────────┐       ┌──────────────────────────────────┐
│  Next.js App (Open Tab)      │       │  PWA Service Worker (`sw.js`)    │
│  • Updates TanStack Query    │       │  • `push` → `showNotification()` │
│  • Increments Bell badge     │       │  • `notificationclick` →         │
│  • Triggers `sonner` toast   │       │    focus/open `action_url`       │
└──────────────────────────────┘       └──────────────────────────────────┘
```

### Why This Architecture Fits LeadPilot
1. **Cross-container fan-out without Redis:** `leadpilot_api` and `leadpilot_worker` run as separate containers (`docker-compose.yml`). Because domain events happen in **both** (API routes and background webhook/broadcast jobs), PostgreSQL `LISTEN/NOTIFY` bridges both processes to active SSE connections without adding Redis.
2. **SSE over WebSockets:** Notifications are server-to-client. SSE works over standard HTTP/HTTPS, reconnects automatically via browser `EventSource` with `Last-Event-ID`, and avoids WebSocket connection-state complexity behind load balancers.
3. **Non-blocking Webhooks:** Meta WhatsApp/Instagram webhooks and AI runs stay fast because Web Push HTTP calls to FCM/Mozilla/Apple push endpoints happen asynchronously in `BackgroundWorker`.

---

## 2. Database Schema & Migrations

Create `backend/app/models/notification.py` and a corresponding Alembic migration.

### 2.1 `notifications`
| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `UUID` | PK (`UUIDMixin`) |
| `organization_id` | `UUID` | FK → `organizations.id` (`ON DELETE CASCADE`), `NOT NULL`, indexed |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL`, indexed |
| `type` | `String(64)` | Indexed (e.g. `HUMAN_HANDOFF`, `LEAD_QUALIFIED`) |
| `priority` | `String(16)` | `LOW` \| `NORMAL` \| `HIGH` \| `URGENT` (default `NORMAL`) |
| `title` | `String(160)` | Short display title |
| `body` | `Text` | Human-readable summary |
| `entity_type` | `String(32)` | Nullable (`lead`, `conversation`, `meeting`, `broadcast`, `import`) |
| `entity_id` | `String(64)` | Nullable (UUID/ID of target entity) |
| `action_url` | `String(512)` | Deep-link route (e.g. `/dashboard/inbox?leadId=...`) |
| `dedup_key` | `String(128)` | Nullable; prevents duplicate alerts within a cooldown window |
| `metadata` | `JSONB` | Default `{}` (lead name, channel, status transition, etc.) |
| `is_read` | `Boolean` | Default `False`, `NOT NULL` |
| `read_at` | `DateTime(timezone=True)` | Nullable |
| `created_at` | `DateTime(timezone=True)` | Default `utc_now`, `NOT NULL` |

**Indexes:**
- `ix_notifications_user_feed`: `(organization_id, user_id, is_read, created_at DESC)` — powers fast feed + unread counts.
- `ix_notifications_dedup`: `(organization_id, user_id, dedup_key, created_at DESC)` — partial index `WHERE dedup_key IS NOT NULL`.

> **Design Decision — One Row Per Recipient:** Writing one `Notification` row per resolved `user_id` (rather than shared `user_id = NULL` broadcasts) keeps `is_read` / `read_at` state clean, avoids join-heavy read-receipt tables, and makes `unread-count` an O(1) index scan.

### 2.2 `push_subscriptions`
| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `UUID` | PK |
| `organization_id` | `UUID` | FK → `organizations.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL`, indexed |
| `endpoint` | `Text` | `UNIQUE`, `NOT NULL` |
| `p256dh` | `String(255)` | `NOT NULL` |
| `auth` | `String(255)` | `NOT NULL` |
| `user_agent` | `String(512)` | Nullable (helps user manage devices in Settings) |
| `is_active` | `Boolean` | Default `True`, `NOT NULL` |
| `failure_count` | `Integer` | Default `0`, `NOT NULL` |
| `last_used_at` | `DateTime(timezone=True)` | Nullable |
| `created_at` | `DateTime(timezone=True)` | Default `utc_now` |

### 2.3 `notification_preferences`
| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `UUID` | PK |
| `organization_id` | `UUID` | FK → `organizations.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `user_id` | `UUID` | FK → `users.id` (`ON DELETE CASCADE`), `NOT NULL` |
| `in_app_enabled` | `Boolean` | Default `True` |
| `push_enabled` | `Boolean` | Default `True` |
| `sound_enabled` | `Boolean` | Default `True` |
| `muted_types` | `JSONB` | Default `[]` (list of muted `NotificationType` strings) |
| `quiet_hours` | `JSONB` | Default `{"enabled": false, "start": "22:00", "end": "08:00", "timezone": "Asia/Kolkata"}` |
| `updated_at` | `DateTime(timezone=True)` | Auto-updated |

**Unique Constraint:** `(organization_id, user_id)`.

---

## 3. Backend Services & Worker Implementation

### 3.1 Configuration (`backend/app/core/config.py`)
Add VAPID and retention settings:
```python
# Notifications & Web Push (VAPID)
VAPID_PUBLIC_KEY: str = ""
VAPID_PRIVATE_KEY: str = ""
VAPID_SUBJECT: str = "mailto:support@leadpilot.com"
NOTIFICATION_RETENTION_DAYS: int = 90
SSE_STREAM_TICKET_TTL_SECONDS: int = 60
```
Add `pywebpush>=2.0.0` to `backend/pyproject.toml`.

### 3.2 `NotificationService` (`backend/app/services/notifications/notification_service.py`)
Core methods:
- `emit(session, *, organization_id, type, title, body, priority="NORMAL", recipient_user_ids=None, entity_type=None, entity_id=None, action_url=None, dedup_key=None, dedup_window_seconds=60, metadata=None)`:
  1. **Recipient Resolution:** If `recipient_user_ids` is `None`, query active members of `organization_id` with `OrganizationRole.OWNER` / `ADMIN` / `MANAGER` (or `UserRole.ADMIN` / `MANAGER`). If an entity has an `assigned_agent_id`, target that agent (plus org admins for `URGENT`/`HUMAN_HANDOFF` if configured).
  2. **Deduplication:** If `dedup_key` is provided, skip creating a duplicate unread notification for the same `(org_id, user_id, dedup_key)` created within `dedup_window_seconds`.
  3. **Preference Check:** Load `NotificationPreference` for target users. Skip `in_app` or `push` channels accordingly, and suppress `push` during `quiet_hours` (except `URGENT` if desired).
  4. **Persist + Notify:** Bulk-insert `Notification` rows, then execute `SELECT pg_notify('notification_events', payload_json)` within the same transaction/session commit so listeners only receive committed notifications.
  5. **Enqueue Push:** For users with `push_enabled=True` and active `PushSubscription`s, enqueue `JobType.DISPATCH_WEB_PUSH` with `{ "notification_id": ..., "user_id": ..., "organization_id": ... }`.

### 3.3 Real-Time SSE Pub/Sub Manager (`backend/app/services/notifications/sse_manager.py`)
A single dedicated `asyncpg` connection per FastAPI worker process (started in `lifespan` in `backend/app/main.py`) runs `LISTEN notification_events`:
- Maintains an in-memory map `subscribers: dict[tuple[UUID, UUID], set[asyncio.Queue]]` keyed by `(organization_id, user_id)`.
- When `pg_notify` arrives, parses `{organization_id, user_id, notification}` and pushes to all matching `asyncio.Queue`s (non-blocking, bounded `maxsize=100` to prevent memory leaks on slow clients).
- On shutdown (`lifespan` exit), cleanly closes the `LISTEN` connection and signals all active SSE generators to exit.

### 3.4 Background Worker (`backend/app/jobs/types.py` & `handlers.py`)
- Add `DISPATCH_WEB_PUSH = "DISPATCH_WEB_PUSH"` and `CLEANUP_NOTIFICATIONS = "CLEANUP_NOTIFICATIONS"` to `JobType`.
- `handle_dispatch_web_push(session, payload)`:
  - Fetches the `Notification` and active `PushSubscription` rows for `(organization_id, user_id)`.
  - Calls `pywebpush.webpush(...)` (run in `asyncio.to_thread` since `pywebpush` uses synchronous `requests`) with JSON payload:
    ```json
    {
      "id": "...",
      "type": "HUMAN_HANDOFF",
      "title": "Human Handoff Requested",
      "body": "Rahul Sharma requested a human agent on WhatsApp",
      "action_url": "/dashboard/inbox?leadId=...",
      "tag": "handoff-lead-<uuid>"
    }
    ```
  - **Error handling:**
    - `404` / `410 Gone`: Immediately set `is_active = False` on that `PushSubscription`.
    - `429` / `5xx` / network timeout: Increment `failure_count` and let `BackgroundWorker` retry with backoff (deactivate if `failure_count >= 10`).
- **Retention Cleanup:** In `scheduler_tick()` (`backend/app/jobs/phase3.py`), run a daily cleanup deleting read notifications older than `NOTIFICATION_RETENTION_DAYS` (90 days).

---

## 4. Event Catalog & Integration Hooks

Emit notifications from the **service / job layer** right after state transitions succeed:

| Event Type | Priority | Trigger Point in Codebase | Recipients | `action_url` |
| :--- | :--- | :--- | :--- | :--- |
| `HUMAN_HANDOFF` | `URGENT` | `LeadStatusMachine` / `conversation_service.py` when status → `HUMAN_HANDOFF` | `assigned_agent_id` (or all org Admins/Managers if unassigned) | `/dashboard/inbox?leadId={lead_id}` |
| `INBOUND_MESSAGE` | `HIGH` | `handle_whatsapp_message_job` / `handle_instagram_message_job` when `lead.status == HUMAN_HANDOFF` or AI is paused | `assigned_agent_id` (deduped 30s per lead) | `/dashboard/inbox?leadId={lead_id}` |
| `LEAD_CREATED` | `NORMAL` | Lead creation service (inbound or manual) | Org Managers / `assigned_agent_id` | `/dashboard/leads?leadId={lead_id}` |
| `LEAD_QUALIFIED` | `HIGH` | Qualification scoring service when status → `QUALIFIED` | `assigned_agent_id` / Org Managers | `/dashboard/leads?leadId={lead_id}` |
| `LEAD_STATUS_CHANGED` | `NORMAL` | Lead status update (`CONVERTED`, `LOST`, `FOLLOW_UP_REQUIRED`) | `assigned_agent_id` (excluding actor who made the change) | `/dashboard/leads?leadId={lead_id}` |
| `MEETING_SCHEDULED` | `HIGH` | `backend/app/api/v1/meetings.py` / meeting service | `assigned_agent_id` + creator | `/dashboard/meetings` |
| `MEETING_CANCELLED` | `NORMAL` | Meeting cancellation / reschedule | `assigned_agent_id` | `/dashboard/meetings` |
| `BROADCAST_COMPLETED` | `NORMAL` | `handle_broadcast_dispatch` on completion or failure | Broadcast creator / Org Admins | `/dashboard/broadcasts` |
| `IMPORT_COMPLETED` | `NORMAL` | `handle_import_run` on completion or failure | Import creator / Org Admins | `/dashboard/leads` |
| `INTEGRATION_ALERT` | `URGENT` | Google/Meta/WhatsApp token expiry or webhook error | Org Admins | `/dashboard/settings` |

---

## 5. Backend API Endpoints (`backend/app/api/v1/notifications.py`)

All endpoints require `get_current_user` + `organization_id` membership check (matching existing `OrgAccessChecker` patterns in `backend/app/dependencies/auth.py`).

1. **`GET /api/v1/notifications`**
   - Query params: `unread_only: bool = False`, `type: str | None = None`, `limit: int = 30`, `cursor: datetime | None = None`.
   - Returns `{ items: NotificationOut[], next_cursor: str | None, unread_count: int }`.
2. **`GET /api/v1/notifications/unread-count`**
   - Returns `{ unread_count: int }`.
3. **`PATCH /api/v1/notifications/{notification_id}/read`**
   - Marks a single notification read (`is_read = True`, `read_at = utc_now()`), scoped to `current_user.id`.
4. **`POST /api/v1/notifications/read-all`**
   - Marks all unread notifications for `(organization_id, current_user.id)` as read.
5. **`POST /api/v1/notifications/stream-ticket`**
   - **Why:** Browser `EventSource` cannot attach `Authorization: Bearer <jwt>` headers, and putting long-lived JWTs in URL query strings leaks them into server/proxy logs.
   - Issues a **60-second, single-use** signed token (or HMAC ticket) bound to `(user_id, organization_id)`.
6. **`GET /api/v1/notifications/stream?ticket=...`**
   - Validates the short-lived ticket.
   - If `Last-Event-ID` header is present, queries missed notifications since that timestamp/ID and replays them first.
   - Streams `id: <uuid>\nevent: notification\ndata: <json>\n\n` and `: keepalive\n\n` every 25s.
   - Sets headers: `Cache-Control: no-cache`, `Connection: keep-alive`, `X-Accel-Buffering: no` (critical for Nginx/reverse proxies).
7. **`POST /api/v1/notifications/push-subscriptions`** & **`DELETE /api/v1/notifications/push-subscriptions`**
   - Upserts or deactivates a browser `PushSubscription`.
8. **`GET /api/v1/notifications/preferences`** & **`PUT /api/v1/notifications/preferences`**
   - Reads/updates `NotificationPreference`.
9. **`POST /api/v1/notifications/test`**
   - Sends a test notification (in-app + push) to the current user so they can verify setup from Settings.

---

## 6. Frontend PWA & Service Worker

### 6.1 Web App Manifest (`frontend/src/app/manifest.ts`)
Use Next.js App Router's native `MetadataRoute.Manifest`:
- `name`: `"LeadFlow AI — WhatsApp Lead CRM"`
- `short_name`: `"LeadFlow AI"`
- `start_url`: `"/dashboard"`
- `display`: `"standalone"`
- `background_color` / `theme_color`: match app dark/brand palette
- `icons`: `192x192` and `512x512` PNG icons (plus `maskable`) stored in `frontend/public/icons/`.

Update `frontend/src/app/layout.tsx` metadata with `appleWebApp: { capable: true, statusBarStyle: "default", title: "LeadFlow AI" }`.

### 6.2 Service Worker (`frontend/public/sw.js`)
Keep `sw.js` focused on **Push & Deep-Linking** (avoid aggressive HTML caching on Next.js App Router authenticated routes):
- **`push` listener:**
  - Parses `event.data.json()`.
  - Calls `self.registration.showNotification(title, { body, icon: "/icons/icon-192.png", badge: "/icons/badge-72.png", tag, data: { url: action_url }, renotify: true })`.
- **`notificationclick` listener:**
  - Closes the notification.
  - Iterates `clients.matchAll({ type: "window", includeUncontrolled: true })`: if an app tab is open, focuses it and navigates (`client.navigate(url)` or `postMessage({ type: "NAVIGATE", url })`); otherwise calls `clients.openWindow(url)`.
- **`pushsubscriptionchange` listener:**
  - Re-subscribes with `applicationServerKey` if the browser rotates keys.

Update `frontend/next.config.ts` `headers()` to serve `/sw.js` with:
- `Content-Type: application/javascript; charset=utf-8`
- `Cache-Control: no-cache, no-store, must-revalidate`

---

## 7. Frontend Notification Center & Hooks

### 7.1 Hooks
- **`frontend/src/hooks/use-notifications.ts`:**
  - `useNotifications({ unreadOnly, type })` (TanStack Query).
  - `useUnreadNotificationCount()` (TanStack Query).
  - `useMarkNotificationRead()` & `useMarkAllNotificationsRead()` (optimistic cache updates).
  - `useNotificationStream()` (mounted once in `AppShell` when authenticated):
    1. Calls `POST /api/v1/notifications/stream-ticket`.
    2. Opens `new EventSource(\`${API_BASE_URL}/api/v1/notifications/stream?ticket=${ticket}\`)`.
    3. On `notification` event:
       - Prepends to `notifications` query cache & increments `unread-count`.
       - Invalidates domain queries (`leads`, `conversations`, `meetings`) if `entity_type` matches so the UI updates live.
       - Triggers `toast(n.title, { description: n.body, action: { label: "View", onClick: () => router.push(n.action_url) } })` via `sonner`.
    4. On `onerror`: closes `EventSource` and reconnects with exponential backoff (fetching a fresh ticket).
- **`frontend/src/hooks/use-push-notifications.ts`:**
  - Registers `/sw.js` via `navigator.serviceWorker.register("/sw.js")`.
  - Exposes `isSupported`, `permission` (`default` | `granted` | `denied`), `isSubscribed`, `subscribe()`, `unsubscribe()`.
  - Converts `NEXT_PUBLIC_VAPID_PUBLIC_KEY` (base64url → `Uint8Array`), calls `pushManager.subscribe({ userVisibleOnly: true, applicationServerKey })`, and syncs to backend.

### 7.2 UI Components
1. **`NotificationBell` (`frontend/src/components/layout/notification-bell.tsx`):**
   - Mounted in `AppShell` (`frontend/src/components/layout/app-shell.tsx`) inside `<header>` next to the theme toggle button.
   - Displays unread badge (`99+` cap).
   - Opens a Popover/Dropdown with:
     - Tabs: **All** | **Unread** | **Handoffs**
     - **"Mark all read"** action
     - Scrollable list with category icons, priority indicator, relative time, and unread dot
     - Click handler: marks read + navigates to `action_url`
     - Inline **"Enable Push Alerts"** banner when `permission === "default"`
2. **Settings Integration (`frontend/src/components/settings/notifications-card.tsx`):**
   - Mounted in `/dashboard/settings`.
   - Toggle switches for **In-App Notifications**, **Browser/PWA Push Notifications** (triggers `subscribe()`/`unsubscribe()`), **Sound**, per-category mute toggles, and a **"Send Test Notification"** button.

---

## 8. Production Readiness & Verification Checklist

### Security & Multi-Tenancy
- [ ] Every notification query & mutation filters by **both** `organization_id` and `current_user.id`.
- [ ] SSE stream uses single-use short-lived tickets (never raw JWTs in URLs).
- [ ] VAPID private key is stored in `.env` / secrets manager only; never exposed to `NEXT_PUBLIC_*`.

### Infrastructure & Proxy Config
- [ ] Reverse proxy (Nginx / Caddy / Cloudflare) disables buffering on `/api/v1/notifications/stream` (`proxy_buffering off; proxy_read_timeout 3600s;`).
- [ ] HTTPS is enabled in production (mandatory requirement for Service Workers and `PushManager`).

### Automated Testing
- [ ] **Backend (`pytest`):**
  - `NotificationService.emit` recipient resolution, `muted_types` filtering, `dedup_key` coalescing, and multi-tenant isolation.
  - API tests for feed pagination, `unread-count`, `read` / `read-all`, `stream-ticket` validation, and `push-subscriptions` CRUD.
  - Worker test for `DISPATCH_WEB_PUSH` (mocking `pywebpush`) verifying `410 Gone` deactivates stale subscriptions.
- [ ] **Frontend & PWA:**
  - Verify `manifest.webmanifest` and `sw.js` registration in Chrome DevTools → Application.
  - Verify offline/background push via DevTools Push trigger and real VAPID flow, confirming `notificationclick` deep-links to `/dashboard/inbox?leadId=...`.

---

## 9. Recommended Implementation Order
1. **Sprint 1 (Backend Foundation):** Migration + models (`notifications`, `push_subscriptions`, `notification_preferences`) + `NotificationService` + REST endpoints.
2. **Sprint 2 (Real-Time + Hooks):** PostgreSQL `LISTEN/NOTIFY` SSE manager + `/stream` endpoint + wire event hooks (`HUMAN_HANDOFF`, `INBOUND_MESSAGE`, `LEAD_QUALIFIED`, `MEETING_SCHEDULED`, `BROADCAST_COMPLETED`).
3. **Sprint 3 (Web Push + PWA):** `DISPATCH_WEB_PUSH` worker job + `manifest.ts` + icons + `public/sw.js` + `use-push-notifications.ts`.
4. **Sprint 4 (UI + Polish):** `NotificationBell` in `AppShell` + `use-notifications.ts` SSE + `sonner` toasts + Settings preferences card + test suite.
