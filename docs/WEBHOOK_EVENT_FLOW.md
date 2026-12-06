# Webhook Event Processing & Idempotency Specification

## 1. Webhook Verification Flow (`GET /webhooks/whatsapp`)

Meta requires an initial verification handshake when registering webhook endpoints in the Developer Portal:

```mermaid
flowchart TD
    A["Incoming GET /webhooks/whatsapp"] --> B{"hub.mode == 'subscribe' ?"}
    B -- No --> C["HTTP 403 Forbidden"]
    B -- Yes --> D{"hub.verify_token == WHATSAPP_VERIFY_TOKEN ?"}
    D -- No --> C
    D -- Yes --> E["Return hub.challenge (HTTP 200 OK)"]
```

---

## 2. Webhook Event Receiving & Deduplication (`POST /webhooks/whatsapp`)

```mermaid
flowchart TD
    A["Incoming POST /webhooks/whatsapp"] --> B["Read Raw Request Bytes"]
    B --> C["Compute HMAC-SHA256 with META_APP_SECRET"]
    C --> D{"Signature matches X-Hub-Signature-256 ?"}
    D -- No --> E["HTTP 401 Unauthorized"]
    D -- Yes --> F["Extract Deterministic Event ID"]
    F --> G{"Event ID exists in webhook_events ?"}
    G -- Yes (Duplicate) --> H["Return HTTP 200 (Duplicate Ignored)"]
    G -- No (New) --> I["Insert into webhook_events (RECEIVED)"]
    I --> J["Enqueue into background_jobs (PENDING)"]
    J --> K["Commit Transaction & Return HTTP 200 Accepted"]
```

---

## 3. Deduplication Key Strategy

Meta automatically retries webhooks if responses take longer than 5 seconds or fail with HTTP 5xx. To prevent duplicate replies or duplicate leads, the system creates a deterministic event key:

- **For Messages**: `msg_{whatsapp_message_id}` (e.g. `msg_wamid.HBgMOTE5...`)
- **For Status Receipts**: `status_{status_id}_{status}` (e.g. `status_wamid.123_delivered`)
- **Fallback**: `payload_{sha256(raw_bytes)}`

Any retry containing an already-processed key is accepted immediately with HTTP 200 and ignored.
