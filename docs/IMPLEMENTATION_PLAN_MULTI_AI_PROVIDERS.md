# Implementation Plan: Plug-and-Play Multi-Provider AI Architecture

## 1. Goal

Make AI providers **plug-and-play** so each workspace (or the platform) can connect and switch between **Google Gemini**, **Anthropic Claude**, **OpenAI**, and **OpenAI-compatible** providers (OpenRouter, Groq, Together, Ollama/vLLM) from the UI—with **fallback across providers**, **per-key rate-limit isolation**, and **accurate token/cost tracking**.

---

## 2. Current State (Observed in Code)

Today `google.genai` is called directly in 6 places:
1. `backend/app/services/ai/client.py` (`GeminiAIClient` — used by `handlers.py`, `agents.py`, `preview.py`)
2. `backend/app/services/ai/structured.py`
3. `backend/app/services/ai/memory_service.py`
4. `backend/app/services/ai/onboarding_assistant.py`
5. `backend/app/services/copilot/service.py`
6. `backend/app/services/knowledge/drive_import.py`

We already have the encrypted `organization_secrets` table and `/api/v1/settings/api-keys` endpoints (`api_keys.py`), which currently support `gemini` and `resend`.

---

## 3. Target Architecture

```text
  Handlers / Copilot / Memory / Onboarding
                    │
                    ▼
     AIProviderFactory.for_organization(org_id, session)
       • Resolves active provider + fallback provider
       • Decrypts org BYOK key from organization_secrets (or platform key)
                    │
                    ▼
          BaseAIProvider (shared runner)
       • Per-key asyncio.Semaphore (concurrency guard)
       • Timeout + jittered exponential backoff
       • Automatic fallback to secondary provider/model
       • Token & cost metrics (AIMetrics)
                    │
      ┌─────────────┼─────────────┬──────────────────┐
      ▼             ▼             ▼                  ▼
GeminiProvider  ClaudeProvider  OpenAIProvider  OpenAICompatProvider
(google-genai)  (Anthropic API) (OpenAI API)   (Groq/OpenRouter/Local)
```

### Key Design Rules
1. **One uniform interface (`BaseAIProvider`):**
   - `generate_structured(system_prompt, user_prompt, response_schema, model, temperature, max_tokens) -> tuple[T, AIMetrics]`
   - `generate_text(...) -> tuple[str, AIMetrics]`
   - `test_connection(model) -> tuple[bool, str]`
2. **No duplicated retry/concurrency logic:** `BaseAIProvider` wraps every provider's `_call_raw(...)` with the semaphore, `asyncio.wait_for`, and jittered retry/fallback.
3. **Structured JSON everywhere:**
   - **Gemini:** `response_mime_type="application/json"` + `response_schema=Schema`
   - **Claude (Anthropic):** Messages API `/v1/messages` with a forced `tool_choice` JSON schema tool (`input_schema=Schema.model_json_schema()`), validated with `Schema.model_validate(...)`
   - **OpenAI / Compatible:** `/v1/chat/completions` with `response_format={"type": "json_schema", ...}` (or `json_object` fallback for compatible servers), validated with `Schema.model_validate_json(...)`
4. **Zero heavy SDK bloat for HTTP providers:** `AnthropicProvider`, `OpenAIProvider`, and `OpenAICompatProvider` can use our existing pooled `get_http_client()` (`httpx.AsyncClient` in `app/core/http.py`) directly—no extra SDK dependencies required.

---

## 4. Phased Implementation Modules

### Module M1 — `BaseAIProvider`, Registry & `GeminiProvider` Refactor
**Files:** `backend/app/services/ai/providers/base.py`, `registry.py`, `gemini.py`, `backend/app/services/ai/client.py`, `structured.py`
- Define `BaseAIProvider`, `AIMetrics`, and `AIProviderRegistry` (`register`, `get`, `list_providers`).
- Extract Gemini logic from `client.py` into `GeminiProvider`.
- Keep `GeminiAIClient` as a thin backwards-compatible facade delegating to `AIProviderRegistry` so all existing tests and callers continue passing without changes.

**Done when:** Existing AI unit/integration tests pass unchanged via `GeminiProvider`.

---

### Module M2 — Add `AnthropicProvider`, `OpenAIProvider` & `OpenAICompatProvider`
**Files:** `backend/app/services/ai/providers/anthropic.py`, `openai.py`, `openai_compat.py`
- **`anthropic` (Claude):** Calls `https://api.anthropic.com/v1/messages` via `get_http_client()` using tool-use schema enforcement for reliable `AIAnalysisResult` JSON output.
- **`openai`:** Calls `https://api.openai.com/v1/chat/completions` with `json_schema` strict structured output.
- **`openai_compatible`:** Subclasses `OpenAIProvider` with configurable `base_url` (e.g., `https://api.groq.com/openai/v1`, `https://openrouter.ai/api/v1`, `http://localhost:11434/v1`).

**Done when:** Unit tests with mocked `httpx` responses verify structured `AIAnalysisResult` parsing, token extraction, and error classification (`429`/`5xx` transient vs `401` auth) for all three providers.

---

### Module M3 — Per-Org Provider Selection, Fallback & `api_keys.py` Expansion
**Files:** `backend/app/api/v1/api_keys.py`, `backend/app/services/ai/factory.py`, `backend/app/jobs/handlers.py`
- Add `anthropic`, `openai`, and `openai_compatible` to `SUPPORTED_PROVIDERS` in `api_keys.py` (with `metadata` supporting `model_name`, `base_url`, and `is_default_ai: bool`).
- Implement live `/test` checks for each provider (lightweight model list / 1-token check).
- Add `AIProviderFactory.for_organization(org_id, session)`:
  - Picks the org's selected active AI provider (or `gemini` platform default).
  - Supports an optional **fallback provider** (e.g., Primary: Claude → Fallback: Gemini) if the primary returns transient `429`/`503`/timeout.
- Wire `handlers.py` (WhatsApp + Instagram) and `preview.py` to use `AIProviderFactory.for_organization(...)`.

**Done when:** Switching an org's active provider from Gemini to Claude or OpenAI routes live WhatsApp/Instagram replies through that provider.

---

### Module M4 — Migrate Remaining Callers & Per-Model Cost Table
**Files:** `memory_service.py`, `onboarding_assistant.py`, `copilot/service.py`, `drive_import.py`, `backend/app/repositories/ai_run_repository.py`
- Replace direct `genai.Client(...)` calls in those 4 services with `AIProviderFactory.for_organization(...)` (or platform provider when org-agnostic).
- Replace the hardcoded `$0.075 / $0.30` cost formula in `AIRunRepository.record_run()` with a model-pricing lookup table (covering Gemini, Claude, and OpenAI models).

**Done when:** `google.genai` is only imported inside `providers/gemini.py`, and dashboard AI cost tracking reflects the actual model used.

---

### Module M5 — Frontend Plug-and-Play Provider UI
**Files:** `frontend/src/components/settings/api-keys-card.tsx`, `frontend/src/hooks/use-api-keys.ts`
- Upgrade the **Settings → API Keys** tab to show all AI providers (**Google Gemini**, **Anthropic Claude**, **OpenAI**, **Custom / OpenAI-Compatible**).
- Add:
  - **"Set as Active AI Provider"** toggle/selector for the workspace
  - **Model preset dropdown + custom model input** per provider
  - **Base URL** input for `openai_compatible`
  - **Test Connection** + **Save Encrypted Key** + **Revert** actions

**Done when:** An admin/owner can add a Claude or OpenAI key, test it, and set it as the workspace's active AI model in one screen.
