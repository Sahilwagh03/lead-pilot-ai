# Outbound Message State Machine & Messaging Policies

## 1. Message Delivery State Machine

Every outbound message tracked in the `messages` table progresses through standard delivery statuses driven by Meta webhook receipts:

```mermaid
stateDiagram-v2
    [*] --> PENDING: Enqueued for Dispatch
    PENDING --> SENT: Dispatched via Cloud API
    PENDING --> FAILED: API Error / Network Timeout
    SENT --> DELIVERED: Recipient Device Received
    SENT --> FAILED: Undeliverable / Number Invalid
    DELIVERED --> READ: Blue Ticks / Read Receipt
```

---

## 2. Customer Service Messaging Window Policies

Meta enforces strict rules regarding when businesses may send free-form messages to customers:

### Standard 24-Hour Customer Service Window
- Triggered each time an incoming message is received from a customer.
- Free-form text and media messages are permitted.
- Expires exactly 24 hours after the timestamp of the latest customer message.

### 72-Hour Click-to-WhatsApp (CTWA) Window
- Triggered when a customer opens WhatsApp from a Meta ad with Click-to-WhatsApp attribution (`referral` object present).
- Under Meta's current policy, conversations initiated from CTWA free-entry points receive an extended 72-hour customer service window where free-form messaging is allowed at zero conversation fee.

### Out-of-Window Messaging Enforcement
- When `customer_service_window_expires_at < current_time`, free-form messaging is prohibited by Meta.
- The backend validates this condition before sending. If outside the window, the request must supply an approved Meta message template (`template_name`). Otherwise, the backend rejects the outbound message with an explanatory HTTP 400 error.
