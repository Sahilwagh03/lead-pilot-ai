# WhatsApp Business App Coexistence Capability Matrix

## 1. Overview
The client desires to use both:
1. Their existing WhatsApp Business mobile app on physical phones.
2. Our custom web dashboard and automated AI engine.

This document formalizes the architectural boundary and actual capabilities of Meta's official WhatsApp Business Platform (Cloud API) regarding coexistence with the WhatsApp Business mobile app.

---

## 2. Formal Capability Matrix

| Capability | Support Status | Platform Reality & Technical Boundary |
| :--- | :--- | :--- |
| **Existing-Number Onboarding** | **SUPPORTED** | A phone number already active on the WhatsApp Business App can be co-registered or migrated to the WhatsApp Cloud API using Meta's Embedded Signup or On-Behalf-Of (OBO) Tech Provider flow. |
| **App-Originated Message Sync** | **CONDITIONAL** | Messages sent by human agents from the mobile WhatsApp Business App may deliver echo webhooks to the Cloud API depending on account coexistence enablement and Meta WABA tiers. When received, the backend tags them as `BUSINESS_APP`. |
| **Historical Chat Sync** | **UNSUPPORTED** | Meta Cloud API **does not** provide an endpoint or webhook to backfill historical conversations that occurred prior to connecting the Cloud API webhook. |
| **Native Label Synchronization** | **UNSUPPORTED** | Meta Cloud API **does not** expose APIs to create, read, update, or sync colored labels from the WhatsApp Business mobile app. All CRM tags must be stored and manipulated in our PostgreSQL database. |
| **Human Reply Detection** | **SUPPORTED** | Outbound echo events or agent replies dispatched via our shared inbox REST API immediately detect human intervention. |
| **Automatic Bot Pausing** | **SUPPORTED** | Once human intervention is detected, the conversation mode immediately transitions to `HUMAN_ACTIVE` or `AI_PAUSED`, suppressing automated AI replies until explicitly resumed. |

---

## 3. Recommended Operational Architecture
1. **Source of Truth**: PostgreSQL serves as the definitive source of truth for lead status, tags, qualification data, and conversation history.
2. **Dashboard-Centric Workflows**: Business agents should primarily manage leads and reply to high-value prospects through our custom dashboard, ensuring complete audit logs and avoiding race conditions.
3. **Fail-Safe Protection**: If an agent replies from the mobile app and Meta delivers an echo event, the backend automatically transitions the conversation to `HUMAN_ACTIVE` mode to prevent conflicting bot replies.
