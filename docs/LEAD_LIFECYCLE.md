# Lead Lifecycle & State Machine Specification

## 1. Overview
The LeadFlow AI system enforces an independent separation between **Lead Status** (business workflow progress) and **Lead Temperature** (urgency and intent score).

---

## 2. Lead Status State Machine

```mermaid
stateDiagram-v2
    [*] --> NEW: First Message
    NEW --> AI_ENGAGED: AI Greets & Welcomes
    NEW --> QUALIFYING: Requirements Mentioned
    NEW --> HUMAN_HANDOFF: Explicit Agent Request
    NEW --> SPAM: Bot / Unrelated

    AI_ENGAGED --> QUALIFYING: Service/Budget Stated
    AI_ENGAGED --> HUMAN_HANDOFF: Agent Request / Escalation
    AI_ENGAGED --> FOLLOW_UP_REQUIRED: Inactive Customer
    AI_ENGAGED --> LOST: Uninterested

    QUALIFYING --> QUALIFIED: All Required Criteria Met
    QUALIFYING --> HUMAN_HANDOFF: Complex Query / Callback Requested
    QUALIFYING --> FOLLOW_UP_REQUIRED: Customer Pauses
    QUALIFYING --> LOST: Out of Scope / Budget Mismatch

    QUALIFIED --> CONVERTED: Human Agent Closes Sale
    QUALIFIED --> FOLLOW_UP_REQUIRED: Quote Sent / Pending Decision
    QUALIFIED --> LOST: Dropped / Competitor Chosen

    HUMAN_HANDOFF --> QUALIFIED: Agent Qualifies
    HUMAN_HANDOFF --> CONVERTED: Agent Closes Sale
    HUMAN_HANDOFF --> LOST: Ineligible
    HUMAN_HANDOFF --> AI_ENGAGED: Agent Resumes AI

    CONVERTED --> FOLLOW_UP_REQUIRED: Up-sell / Cross-sell
    LOST --> NEW: Customer Re-engages
```

### Terminal Status Protection
Terminal statuses include:
- `CONVERTED`: Successful customer acquisition.
- `LOST`: Customer declined or dropped out.
- `SPAM`: Unsolicited or invalid traffic.

> [!IMPORTANT]
> The automated AI classification engine is **strictly forbidden** from overwriting terminal statuses. Only an authenticated human agent or authorized system rule can transition a lead out of terminal status.

---

## 3. Lead Temperature & Deterministic Scoring Engine

Lead temperature is computed dynamically from qualification progress and intent signals:

| Criteria | Points |
| :--- | :--- |
| **Service identified** (e.g. Website, SEO, Meta Ads) | **+15** |
| **Budget provided** (minimum or maximum stated) | **+20** |
| **Timeline provided** | **+15** |
| **Urgent timeline bonus** (within 30 days / ASAP) | **+20** |
| **Callback requested** (customer explicitly requests call) | **+20** |
| **Explicit buying intent** (high intent detected) | **+10** |
| **Maximum Score** | **100** |

### Configurable Temperature Thresholds
- **HOT**: Score 70 – 100
- **WARM**: Score 40 – 69
- **COLD**: Score 0 – 39

Lead score and temperature are recalculated progressively with each customer turn without assuming missing data means disinterest.
