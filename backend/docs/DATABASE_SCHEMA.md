# Database Architecture & Entity-Relationship Schema

## 1. Overview
The LeadPilot WhatsApp AI Lead CRM backend utilizes a normalized PostgreSQL relational database. All entity primary keys use UUIDs (version 4) for distributed safety and clean external API contracts. All timestamps are timezone-aware UTC (`TIMESTAMP WITH TIME ZONE`).

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ leads : "assigned to"
    users ||--o{ conversations : "assigned to"
    users ||--o{ conversation_assignments : "assigned"
    users ||--o{ lead_tags : "manually assigned"

    leads ||--o{ conversations : "has"
    leads ||--o{ lead_status_history : "records"
    leads ||--o{ lead_tags : "categorized with"
    leads ||--o{ campaign_attributions : "attributed to"
    leads ||--o| lead_qualifications : "captures"

    tags ||--o{ lead_tags : "links"

    conversations ||--o{ messages : "contains"
    conversations ||--o{ conversation_assignments : "tracked in"
    conversations ||--o{ ai_runs : "analyzed by"

    background_jobs }o--|| conversations : "serialized on"
```

---

## 3. Table Specifications

### 3.1 `users`
System accounts for agents, managers, and administrators.
- `id`: UUID (PK)
- `name`: VARCHAR(255)
- `email`: VARCHAR(255) (UNIQUE, INDEX)
- `password_hash`: VARCHAR(255) (Argon2id hash)
- `role`: VARCHAR(32) (`ADMIN`, `MANAGER`, `AGENT`)
- `is_active`: BOOLEAN (DEFAULT TRUE)
- `created_at`: TIMESTAMPTZ
- `updated_at`: TIMESTAMPTZ

### 3.2 `leads`
Prospects acquired through Meta Click-to-WhatsApp ads or organic WhatsApp chats.
- `id`: UUID (PK)
- `whatsapp_phone`: VARCHAR(32) (UNIQUE, INDEX)
- `whatsapp_contact_id`: VARCHAR(64) (Nullable)
- `name`: VARCHAR(255) (Nullable)
- `email`: VARCHAR(255) (Nullable)
- `source`: VARCHAR(32) (`META_AD`, `ORGANIC_WHATSAPP`, `REFERRAL`, `MANUAL`, `UNKNOWN`)
- `current_status`: VARCHAR(32) (`NEW`, `AI_ENGAGED`, `QUALIFYING`, `QUALIFIED`, `FOLLOW_UP_REQUIRED`, `HUMAN_HANDOFF`, `CONVERTED`, `LOST`, `SPAM`) (INDEX)
- `temperature`: VARCHAR(32) (`HOT`, `WARM`, `COLD`, `UNCLASSIFIED`) (INDEX)
- `lead_score`: INTEGER (DEFAULT 0)
- `assigned_agent_id`: UUID (FK `users.id` ON DELETE SET NULL, INDEX)
- `first_contact_at`: TIMESTAMPTZ
- `last_contact_at`: TIMESTAMPTZ (INDEX)
- `last_customer_message_at`: TIMESTAMPTZ (Nullable)
- `last_agent_message_at`: TIMESTAMPTZ (Nullable)
- `created_at`: TIMESTAMPTZ
- `updated_at`: TIMESTAMPTZ

### 3.3 `conversations`
Active chat sessions mapping to a specific customer channel.
- `id`: UUID (PK)
- `lead_id`: UUID (FK `leads.id` ON DELETE CASCADE, INDEX)
- `channel`: VARCHAR(32) (DEFAULT 'WHATSAPP')
- `mode`: VARCHAR(32) (`AI_ACTIVE`, `HUMAN_ACTIVE`, `AI_PAUSED`) (INDEX)
- `assigned_agent_id`: UUID (FK `users.id` ON DELETE SET NULL, INDEX)
- `last_message_at`: TIMESTAMPTZ (INDEX)
- `last_customer_message_at`: TIMESTAMPTZ (Nullable)
- `customer_service_window_expires_at`: TIMESTAMPTZ (INDEX)
- `ai_paused_until`: TIMESTAMPTZ (Nullable)
- `created_at`: TIMESTAMPTZ
- `updated_at`: TIMESTAMPTZ

### 3.4 `messages`
Individual communications within a conversation.
- `id`: UUID (PK)
- `conversation_id`: UUID (FK `conversations.id` ON DELETE CASCADE, INDEX)
- `whatsapp_message_id`: VARCHAR(128) (UNIQUE, INDEX)
- `direction`: VARCHAR(16) (`INBOUND`, `OUTBOUND`, INDEX)
- `sender_type`: VARCHAR(32) (`CUSTOMER`, `AI`, `HUMAN_AGENT`, `BUSINESS_APP`, `SYSTEM`, INDEX)
- `message_type`: VARCHAR(32) (`TEXT`, `IMAGE`, `DOCUMENT`, `AUDIO`, `VIDEO`, `INTERACTIVE`, `TEMPLATE`, `UNSUPPORTED`)
- `content`: TEXT (Nullable)
- `media_metadata`: JSON (Nullable)
- `delivery_status`: VARCHAR(32) (`PENDING`, `SENT`, `DELIVERED`, `READ`, `FAILED`, INDEX)
- `reply_to_message_id`: VARCHAR(128) (Nullable)
- `sent_at`: TIMESTAMPTZ (Nullable)
- `received_at`: TIMESTAMPTZ (Nullable)
- `created_at`: TIMESTAMPTZ (INDEX)

### 3.5 `tags` & `lead_tags`
CRM categorization and multi-tagging.
- `tags`:
  - `id`: UUID (PK)
  - `name`: VARCHAR(64) (UNIQUE, INDEX)
  - `category`: VARCHAR(32) (`SERVICE`, `INTENT`, `BUDGET`, `TIMELINE`, `CUSTOM`)
  - `description`: TEXT (Nullable)
  - `color`: VARCHAR(16)
  - `is_active`: BOOLEAN (DEFAULT TRUE)
  - `created_at`: TIMESTAMPTZ
- `lead_tags`:
  - `lead_id`: UUID (FK `leads.id` ON DELETE CASCADE, Composite PK)
  - `tag_id`: UUID (FK `tags.id` ON DELETE CASCADE, Composite PK)
  - `assigned_by`: UUID (FK `users.id` ON DELETE SET NULL, Nullable)
  - `assignment_source`: VARCHAR(32) (`AI`, `RULE`, `HUMAN`)
  - `created_at`: TIMESTAMPTZ

### 3.6 `lead_qualifications`
Progressive qualification attributes.
- `id`: UUID (PK)
- `lead_id`: UUID (FK `leads.id` ON DELETE CASCADE, UNIQUE, INDEX)
- `interested_service`: VARCHAR(128) (Nullable)
- `budget_min`: NUMERIC(12, 2) (Nullable)
- `budget_max`: NUMERIC(12, 2) (Nullable)
- `currency`: VARCHAR(8) (DEFAULT 'INR')
- `expected_timeline`: VARCHAR(64) (Nullable)
- `location`: VARCHAR(128) (Nullable)
- `requirements`: TEXT (Nullable)
- `callback_requested`: BOOLEAN (DEFAULT FALSE)
- `preferred_callback_time`: VARCHAR(128) (Nullable)
- `qualification_completed`: BOOLEAN (DEFAULT FALSE)
- `confidence_score`: FLOAT (Nullable)
- `last_analyzed_at`: TIMESTAMPTZ (Nullable)
- `created_at`: TIMESTAMPTZ
- `updated_at`: TIMESTAMPTZ

### 3.7 `campaign_attributions`
Meta Click-to-WhatsApp referral parameters.
- `id`: UUID (PK)
- `lead_id`: UUID (FK `leads.id` ON DELETE CASCADE, INDEX)
- `conversation_id`: UUID (FK `conversations.id` ON DELETE SET NULL, INDEX)
- `source_type`: VARCHAR(64)
- `source_id`: VARCHAR(128) (Meta Ad ID, INDEX)
- `source_url`: TEXT (Nullable)
- `source_metadata`: JSON (Headline, Body, Creative details)
- `ctwa_clid`: VARCHAR(256) (Click ID, INDEX)
- `first_seen_at`: TIMESTAMPTZ
- `created_at`: TIMESTAMPTZ

### 3.8 `knowledge_entries`
Ground truth business knowledge for AI responses.
- `id`: UUID (PK)
- `category`: VARCHAR(32) (`BUSINESS_INFO`, `SERVICES`, `PRICING`, `FAQ`, `PROCESS`, `POLICIES`, `CONTACT`, `OTHER`, INDEX)
- `title`: VARCHAR(255) (INDEX)
- `question`: TEXT (Nullable)
- `answer`: TEXT (Nullable)
- `content`: TEXT
- `language`: VARCHAR(8) (DEFAULT 'en', INDEX)
- `is_active`: BOOLEAN (DEFAULT TRUE, INDEX)
- `created_at`: TIMESTAMPTZ
- `updated_at`: TIMESTAMPTZ

### 3.9 `background_jobs`
Durable PostgreSQL background queue.
- `id`: UUID (PK)
- `job_type`: VARCHAR(64) (INDEX)
- `payload`: JSON
- `status`: VARCHAR(32) (`PENDING`, `RUNNING`, `COMPLETED`, `FAILED`, `DEAD_LETTER`, INDEX)
- `attempts`: INTEGER (DEFAULT 0)
- `max_attempts`: INTEGER (DEFAULT 5)
- `next_run_time`: TIMESTAMPTZ (INDEX)
- `lock_owner`: VARCHAR(128) (Nullable)
- `lock_expiry`: TIMESTAMPTZ (Nullable)
- `error_details`: TEXT (Nullable)
- `conversation_id`: UUID (Nullable, INDEX for conversation serialization)
- `created_at`: TIMESTAMPTZ
- `updated_at`: TIMESTAMPTZ

### 3.10 `webhook_events`
Meta webhook deduplication and audit trail.
- `id`: UUID (PK)
- `event_id`: VARCHAR(255) (UNIQUE, INDEX)
- `event_type`: VARCHAR(64)
- `processing_status`: VARCHAR(32) (`RECEIVED`, `PROCESSING`, `COMPLETED`, `FAILED`, `IGNORED`, INDEX)
- `received_at`: TIMESTAMPTZ
- `processed_at`: TIMESTAMPTZ (Nullable)
- `payload`: JSON

### 3.11 `ai_runs`
Token tracking, latency, and estimated cost observability.
- `id`: UUID (PK)
- `conversation_id`: UUID (FK `conversations.id` ON DELETE SET NULL, INDEX)
- `model`: VARCHAR(64)
- `input_token_count`: INTEGER (DEFAULT 0)
- `output_token_count`: INTEGER (DEFAULT 0)
- `estimated_cost`: NUMERIC(8, 5) (DEFAULT 0.0)
- `latency`: FLOAT (DEFAULT 0.0)
- `status`: VARCHAR(32) (`SUCCESS`, `FAILED`)
- `error`: TEXT (Nullable)
- `created_at`: TIMESTAMPTZ (INDEX)
