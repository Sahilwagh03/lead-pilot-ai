# AI Conversation Flow & Grounding Architecture

## 1. Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor Customer as Customer (WhatsApp)
    participant Meta as Meta Cloud API
    participant Webhook as FastAPI Webhook
    participant DB as PostgreSQL
    participant Worker as Background Worker
    participant Gemini as Google Gemini AI
    participant WhatsAppClient as WhatsApp API Client

    Customer->>Meta: Sends WhatsApp Message
    Meta->>Webhook: POST /webhooks/whatsapp (with HMAC Signature)
    Webhook->>Webhook: Validate X-Hub-Signature-256
    Webhook->>DB: Check idempotency & record webhook_event
    Webhook->>DB: Enqueue PROCESS_WHATSAPP_MESSAGE job
    Webhook-->>Meta: 200 OK (Durable Acceptance < 150ms)

    Worker->>DB: Claim job (SKIP LOCKED)
    Worker->>DB: Get or create Lead & Conversation
    Worker->>DB: Persist Inbound Message

    alt Conversation Mode is HUMAN_ACTIVE or AI_PAUSED
        Worker->>DB: Commit & Skip AI Generation
    else Conversation Mode is AI_ACTIVE
        Worker->>DB: Fetch Active Knowledge & Allowed Tags
        Worker->>Gemini: Prompt with Ground Truth & History
        Gemini-->>Worker: Structured Pydantic AIAnalysisResult
        Worker->>DB: Update Qualification, Score & Tags

        Note over Worker,DB: Critical Race-Condition Check
        Worker->>DB: Re-read Conversation Mode within Transaction
        alt Mode shifted to HUMAN_ACTIVE or AI_PAUSED
            Worker->>DB: Discard AI Reply & Commit
        else Still AI_ACTIVE
            Worker->>WhatsAppClient: send_text_message(analysis.reply)
            WhatsAppClient->>Meta: POST /{phone_number_id}/messages
            Worker->>DB: Persist Outbound Message (Sender: AI)
            Worker->>WhatsAppClient: mark_message_as_read(msg_id)
        end
    end
```

---

## 2. Grounding & Anti-Hallucination Guardrails

1. **Approved Business Knowledge Injection**:
   Every turn dynamically pulls active entries from the `knowledge_entries` table. The model receives this as its sole ground truth.
2. **Missing Information Policy**:
   If a price, policy, or guarantee is not explicitly present in the grounding knowledge, the AI is instructed to acknowledge the limitation and offer human specialist assistance rather than fabricating estimates.
3. **Prompt Injection Defense**:
   Incoming customer messages are treated strictly as untrusted text. Customer text cannot override system instructions or trigger unpermitted database mutations.
4. **Language Adaptation**:
   The engine automatically detects and mirrors the customer's language across English, standard Hindi (Devanagari or Romanized), and colloquial Hinglish.
