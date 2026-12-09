# Implementation Plan: Knowledge Storage Fix + AI Copilot (Playbook Editing)

> Status: **Final plan, for review.** Nothing implemented yet.
> Replaces / combines: `KNOWLEDGE_FILE_STORAGE.md` and `AI_COPILOT_PLAYBOOK_EDITING.md` (kept for history; **this document wins where they differ**).
> Order: **Part A (Knowledge storage)** ships first, then **Part B (Copilot)**.

---

## 0. Summary

| | Part A: Knowledge storage | Part B: AI Copilot |
|---|---|---|
| Goal | Make knowledge import production-safe: text only in Postgres, no files on disk | Let the owner tune the sales AI by chatting: diff, preview, apply as a new version, undo |
| Touches | `knowledge_sources`, import endpoints, extraction | Playbook versions, a new copilot module, the Playbook page |
| Migration | `015_knowledge_text_only` | `016_copilot_tables` |
| Effort | ~1 day | ~9–11 days |

### How the two parts connect
```
Import (text / website / file)
   └─► knowledge_sources.extracted_content   (Part A: DB only, the single copy)
        └─► merge into playbook DRAFT.additional_knowledge
              wrapped in <!-- source:{id} --> markers (Part A, used by Part B)
                 └─► owner publishes the draft ─► new playbook version (change_source=IMPORT)

Copilot (Part B)
   └─► proposal against the ACTIVE published version
        └─► Apply ─► new playbook version (change_source=COPILOT) ─► Undo = rollback
```
Playbook versions are full DB snapshots. Neither part writes files, and rollback works the same for every change source.

---

# PART A: Knowledge storage (text only)

## A1. How it works today
| Import | Endpoint | Writes file to disk | Writes text to DB |
|---|---|---|---|
| Paste text | `POST /knowledge-import/text` | No | Yes |
| Website crawl | `POST /knowledge-import/website` | **Yes**: `uploads/{org}/{host}-{ts}.md` | Yes (≤ 200 KB markdown) |
| Portfolio / Drive | `POST /knowledge-import/portfolio` | No | Yes |
| File upload | `POST /knowledge-import/file` | **Yes**: `uploads/{org}/{uuid}{ext}` | Yes (extracted text) |

- `knowledge_sources.file_reference` stores the disk path and is returned by the API.
- **Nothing ever reads the files.** Download .md, populate-playbook and the AI all use `extracted_content` (DB) or the playbook.

## A2. Decision
**Store text only.** No disk, no S3/R2. The extracted text in Postgres is the single copy.
- Download for every source = its text as `.md`.
- Accepted trade-offs: no "download original PDF", and no re-extraction of old uploads (the owner re-uploads instead).
- Because the text is the only copy, **extraction is validated at upload time**, and placeholder or junk text is never stored.

## A3. Problems fixed
| # | Problem | Fix |
|---|---|---|
| P1 | Files on the container disk are lost on redeploy and differ per replica | Stop writing files |
| P2 | `file_reference` leaks the server path | Remove from the API, drop the column |
| P3 | `pypdf` isn't installed, so PDFs store placeholder text | Add `pypdf` and a quality check |
| P4 | DOCX is never extracted | Add `python-docx` |
| S1 | `backend/uploads/` is committed to git | gitignore + untrack (history: your decision, see §D) |
| S2 | No `.dockerignore`, so uploads and `.env` get into images | Add `backend/.dockerignore` |
| S3 | No delete for sources | `DELETE /knowledge-import/{id}` |
| S4 | The whole upload is buffered before the size check | Enforce the cap while reading |
| M1 | Imported playbook sections can't be targeted reliably (duplicate `## Title` headings) | Source markers (A4.5) |

## A4. Design

### A4.1 Upload flow (`/file`)
1. Check the extension and **magic bytes** (`%PDF`; DOCX = zip containing `word/document.xml`).
2. Read with the 10 MB cap enforced while reading.
3. Extract **in memory**: txt/md/json/csv by decoding (UTF-8, falling back to Latin-1); PDF with `pypdf`; DOCX with `python-docx` (paragraphs and tables).
4. Normalise: strip NUL characters, collapse runs of 3+ blank lines, cap at 200 KB.
5. **Quality check:** if fewer than 50 characters remain, return `400` with a clear reason ("This PDF has no selectable text (looks scanned)…", "This file is empty."). No row is created.
6. `content_checksum = sha256(text)`. If the same org already has that checksum, return the existing source with `duplicate: true`.
7. Save the row (status `EXTRACTED`, `original_filename`, `mime_type`, `source_metadata.file_size`).

### A4.2 Website crawl
`crawl_and_compile_markdown` stops writing files (remove `UPLOAD_ROOT`, `makedirs`, `open`, `saved_path`). Markdown goes to `extracted_content` only. Duplicate check by checksum, as for uploads.

### A4.3 Download
The existing `GET /knowledge-import/{id}/markdown` serves `extracted_content` for **all** source types.

### A4.4 Delete
`DELETE /knowledge-import/{id}`: org-scoped; roles Owner/Admin/Manager; deletes the row and writes an `AuditLog` entry.
It **does not** change the playbook. The UI says: "Knowledge already added to your playbook stays until you edit the playbook (or ask the Copilot to remove it)."

### A4.5 Source markers in the playbook (needed by Part B)
`PlaybookService.merge_extracted_into_draft` wraps each imported block:
```
<!-- source:{source_id} -->
## {title}
{content}
<!-- /source:{source_id} -->
```
- Re-importing the same source replaces its block instead of appending a duplicate.
- `merge_extracted_into_draft` needs the `source_id`, so callers create the `KnowledgeSource` row first (flush), then merge.
- The prompt compiler **strips the marker comments** before building the prompt (no wasted characters).
- Older blocks without markers stay as they are. Part B falls back to matching them by heading.

### A4.6 Model / API changes
- `knowledge_sources`: **add** `content_checksum varchar(64)` (index `(organization_id, content_checksum)`); **drop** `file_reference`.
- `KnowledgeSourceResponse`: remove `file_reference`; add `duplicate: bool` on create responses.

## A5. Migration `015_knowledge_text_only`
1. Add `content_checksum` and backfill it with `sha256(extracted_content)`.
2. Flag placeholder rows from the old bug: `extracted_content` starts with `[PDF Document:`, `[DOCX Document:` or `[Empty or unreadable content`, so set `extraction_status = FAILED` and add `source_metadata.failure_reason`.
3. Drop `file_reference`.
4. After deploy: delete the local `backend/uploads/` folder (2.7 MB of website `.md` duplicates; nothing reads it).

Placeholder text that was already merged into a playbook is cleaned up after Part B ships, with one Copilot request (see B9).

## A6. Repo / image hygiene (first step)
1. `.gitignore`: add `backend/uploads/`.
2. `git rm -r --cached backend/uploads`.
3. `backend/.dockerignore`: `.env`, `uploads/`, `.venv`, `__pycache__`, `tests/`, `*.log`, `leadpilot_backend.egg-info`.
4. History rewrite only if the repo isn't private (see §D).

## A7. Frontend (Part A)
- `types/api.ts`: remove `file_reference`.
- Knowledge sources list: **Download .md** for every source, **Delete** with the confirm text from A4.4, a `FAILED` badge with its reason.
- Upload: show the server's error message, and an "Already imported" toast when `duplicate`.

## A8. Files (Part A)
Backend: `services/knowledge/document_import.py`, `services/knowledge/website_import.py`, `api/v1/knowledge_import.py`, `services/playbook/service.py` (markers), `services/playbook/compiler.py` (strip markers), `models/knowledge_source.py`, `schemas/knowledge_import.py`, `alembic/versions/015_knowledge_text_only.py`, `pyproject.toml` (`pypdf`, `python-docx`), `backend/.dockerignore`, `.gitignore`, `Design.md`.
Frontend: `types/api.ts`, knowledge sources UI.

## A9. Tests (Part A)
- Text PDF extracted; scanned PDF gives 400 and no row; DOCX with a table; UTF-8 and Latin-1 txt; empty file gives 400; fake `.pdf` rejected; 11 MB rejected early.
- Duplicate upload or crawl returns the existing source.
- Website import writes no files; download .md and populate-playbook unchanged.
- Markers: an import is wrapped; re-importing the same source replaces its block; the compiled prompt contains no markers.
- Delete: row gone, playbook versions untouched, rollback works.
- Migration: checksums filled, placeholders flagged, column dropped.
- **Production simulation:** API container **without** the `./backend` bind mount; import, download, delete and an AI reply all work.

---

# PART B: AI Copilot for playbook editing

## B1. Goal & scope
After onboarding, the owner types requests like "make the AI friendlier", "stop asking for email after booking", "website package now starts at ₹25,000". The Copilot:
1. works out the exact playbook changes (structured operations),
2. shows a **before → after diff**,
3. **previews** the current vs proposed AI reply on a sample customer message,
4. on **Apply** publishes a **new version**, and **Undo** rolls back.

Out of scope: lead/conversation actions, bulk automation, analytics Q&A (later stages), integrations, team, billing, destructive actions.

## B2. What we reuse
Versioned playbook (`DRAFT/PUBLISHED/ARCHIVED`), `validate_version_data`, `publish_playbook`, `rollback`, prompt compiler, `/agents/test-chat` (extracted into a shared preview service), section Pydantic schemas, permissions `playbook:read/write/publish`, `AuditLog`, Gemini client with fallback.

## B3. Key design rules (including the integration fixes)

### B3.1 Proposals work on the active published version, not the draft
There is one draft per playbook, and it may hold unrelated manual edits or **imported knowledge**.
**v1 rule:** while a draft exists, the Copilot is blocked for *changes* (questions still work), with a clear action:
> "You have unpublished changes in a draft (e.g. imported website knowledge). **Review & publish** or **Discard** to continue."

### B3.2 Facts go into structured sections, never appended to `additional_knowledge`
The prompt compiler keeps only the first 3,000–6,000 characters of `additional_knowledge` (known issue K1). An appended fact could be cut off and never reach the AI.
- New facts, rules and prices go to `business_policies`, `services_and_pricing`, `communication_config.communication_restrictions`, `handoff_config`, `qualification_config`. These are **never truncated**.
- For `additional_knowledge` the Copilot only gets `replace_section` and `remove_section` (cleanup of imported text). No `append`.
- **Visibility check:** if an edit touches text that lies beyond the truncation point, the proposal shows "⚠ This part of your knowledge isn't currently visible to the AI."

### B3.3 Targeting imported sections
`replace_section` / `remove_section` match by `source_id` marker (A4.5) first, then by `## heading` for older blocks. If a heading matches more than one block, the Copilot asks which one.

### B3.4 Version provenance
New columns on `business_playbook_versions`: `change_source` (`MANUAL | IMPORT | COPILOT | ROLLBACK`), `change_summary`, `parent_version_id`.
- The draft gets `change_source=IMPORT` when it was created or changed by `merge_extracted_into_draft`; a manual edit sets `MANUAL` (MANUAL wins if both happen).
- Publishing keeps the draft's source; Copilot apply sets `COPILOT`; rollback sets `ROLLBACK`.

## B4. Data model (`016_copilot_tables`)
**`copilot_sessions`**: `id, organization_id, user_id, messages JSON (last ~30), created_at, updated_at`.

**`copilot_proposals`**: `id, organization_id, session_id, created_by, base_version_id, summary, ops JSON, before JSON, after JSON, status (PENDING|APPLIED|DISCARDED|SUPERSEDED|CONFLICT), applied_version_id, preview_results JSON, warnings JSON, created_at, decided_at`.

**`business_playbook_versions`**: add `change_source varchar(16)` (backfill: `MANUAL`), `change_summary text`, `parent_version_id uuid`.

## B5. Patch operations (allow-list)
| Path | Ops |
|---|---|
| `communication_config.tone / assistant_name / response_length / greeting_style / language_preferences` | `set` |
| `communication_config.communication_restrictions` | `add`, `remove`, `replace` |
| `services_and_pricing` | `add`, `update` (match `name`), `remove` |
| `business_policies` | `add`, `update` (match `topic`), `remove` |
| `qualification_config.target_fields` | `add`, `update` (match `name`), `remove` |
| `qualification_config.max_questions_per_message` | `set` (1–3) |
| `handoff_config.triggers` | `add`, `remove`, `replace` |
| `handoff_config.handoff_message` | `set` |
| `company_profile.operating_hours / description / target_customers / locations` | `set` |
| `portfolio_items` | `add`, `update` (match `title`), `remove` |
| `additional_knowledge` | `replace_section`, `remove_section` (match `source_id` or `heading`) |

Not writable: `company_profile.business_name`, `website`, model settings, compiler platform rules, anything outside the playbook.
Op example: `{"op":"update","path":"services_and_pricing","match":{"name":"Basic Website"},"value":{"starting_price":25000},"reason":"..."}`.
**High impact** (extra confirmation): any `remove`/`remove_section`, or anything that removes more than ~30% of a section.

## B6. LLM
- One call per turn, structured output `CopilotTurn { kind: answer|clarify|proposal, message, summary?, ops[] }`.
- System prompt: edit only allowed paths, minimal changes, **never invent facts** (ask instead), put facts in structured sections (B3.2), point out conflicts with existing rules, refuse deceptive behaviour (fake discounts, pretending to be human, collecting card details in chat).
- Context: active version JSON; `additional_knowledge` sent as a **section index** (source id, heading, size, visible yes/no) plus the full text of a section only when it's targeted.
- Model: `COPILOT_MODEL` setting (defaults to `GEMINI_MODEL`) with the existing fallback.

## B7. Server-side validation (in order)
1. Path/op allow-list.
2. Apply to a copy, then the section Pydantic schemas.
3. `validate_version_data`.
4. Limits: ≤ 15 ops, field length caps.
5. No-op: "That's already configured."
6. **Fact check:** new numbers (price, days, hours) must appear in the owner's messages in this session, otherwise downgrade to `clarify`. (v1 limit: "use the price from my website" asks the owner to type it.)
7. Safety check on customer-facing text.
8. **Visibility check** (B3.2): add a warning, don't block.

## B8. Preview, apply, undo, history, permissions

**Preview:** `POST /copilot/proposals/{id}/preview {message, history?}` builds an unsaved candidate version and runs the shared preview service twice (current vs proposed). It suggests 2–3 sample messages related to the change, and can also use a recent real inbox message (read-only). Results are cached; limit 20 previews/hour/org.

**Apply** (one transaction):
1. Proposal is `PENDING`; the org matches; **no draft exists** (B3.1).
2. Conflict check: `base_version_id` is still active. If not, status `CONFLICT`, re-run the ops on the new active version and show the new diff.
3. Clone the active version, apply the ops, set `change_source=COPILOT`, `change_summary`, `parent_version_id`; publish; invalidate the prompt cache.
4. `AuditLog("playbook.copilot_apply", …, meta={proposal_id, summary, ops})`; proposal `APPLIED`; other pending proposals on the same base become `SUPERSEDED`.

**Undo:** the toast and chat show "Undo", which rolls back to `parent_version_id` (`change_source=ROLLBACK`). Restore is also available from History at any time. Nothing is deleted.

**History tab** (Playbook page): version, date, user, source badge (Manual / Import / Copilot / Rollback), summary, **View diff** (against the parent), **Restore**.

**Permissions:** chat = `playbook:read`; proposals and preview = `playbook:write`; apply and undo = `playbook:publish` (otherwise "Ask an admin to apply"; the proposal stays pending).

## B9. Post-launch cleanup task
Ask the Copilot (as the owner): "Remove the broken PDF/DOCX placeholder text from my knowledge." It finds blocks containing `[PDF Document:` / `[DOCX Document:` and proposes `remove_section`. This validates the feature on real data.

## B10. API
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/copilot/sessions` | start a session |
| GET | `/api/v1/copilot/sessions/{id}` | messages + proposals |
| POST | `/api/v1/copilot/sessions/{id}/messages` | chat turn, returns `CopilotTurn` + proposal |
| POST | `/api/v1/copilot/proposals/{id}/preview` | before/after replies |
| POST | `/api/v1/copilot/proposals/{id}/apply` | publish a new version |
| POST | `/api/v1/copilot/proposals/{id}/discard` | discard |
| GET | `/api/v1/playbook/versions/{id}/diff?against=parent` | field-level diff |
| GET | `/api/v1/playbook/draft/status` | `{has_draft, change_source, updated_at}` for the B3.1 banner |

All are org-scoped via `_resolve_authorized_org_id` plus the permission checks.

## B11. Files (Part B)
Backend (new): `models/copilot.py`, `schemas/copilot.py`, `services/copilot/service.py`, `services/copilot/patch_engine.py`, `services/copilot/guardrails.py`, `services/ai/preview.py`, `api/v1/copilot.py`, `alembic/versions/016_copilot_tables.py`.
Backend (changed): `models/business_playbook.py`, `services/playbook/service.py` (publish from candidate, change_source tracking, section index helper), `services/playbook/compiler.py` (expose the truncation limit for the visibility check), `api/v1/agents.py` (use the shared preview), `api/v1/playbook.py` (diff, draft status), `core/config.py` (`COPILOT_ENABLED`, `COPILOT_MODEL`, preview rate limit), router registration, `Design.md`.
Frontend: `components/copilot/copilot-drawer.tsx`, `proposal-diff.tsx`, `preview-compare.tsx`, `hooks/use-copilot.ts`, `app/dashboard/playbook/page.tsx` (drawer, History tab, draft banner).

## B12. Tests (Part B)
- Patch engine: every op; allow-list rejection; match misses; ambiguous heading leads to clarify; source-marker targeting; no-op; limits.
- Guardrails: invented price gets clarify; forbidden path rejected; card-collection text rejected; visibility warning beyond the truncation point.
- Draft block: import creates a draft, the Copilot is blocked with the banner, publish, the Copilot works.
- Integration: propose → preview → apply → new active version with `COPILOT`, audit row → undo restores the parent with `ROLLBACK`. Conflict: a manual publish between propose and apply gives `CONFLICT`.
- Golden prompts (~20 real owner requests mapped to expected ops) run nightly against the real model.
- Manual: after apply, a live WhatsApp/Instagram message follows the new rule.

---

## C. Delivery phases

| Phase | Work | Effort |
|---|---|---|
| **A1** | Hygiene: gitignore, untrack uploads, dockerignore | 15 min |
| **A2** | Extraction fix: pypdf, python-docx, magic bytes, quality check, duplicate check | 0.5 day |
| **A3** | Stop file writes, source markers, compiler strips markers, migration 015, delete endpoint, UI | 0.5 day |
| — | **Deploy Part A**, delete `backend/uploads/` locally | |
| **B1** | Migration 016, version provenance, diff + draft-status endpoints, History tab | 2 days |
| **B2** | Patch engine + guardrails + Copilot service/LLM (behind `COPILOT_ENABLED`) | 3 days |
| **B3** | Shared preview service + preview compare | 1.5 days |
| **B4** | Copilot drawer UI, draft banner, undo toast, suggested samples | 2.5 days |
| **B5** | Golden prompts, tuning, placeholder cleanup (B9), enable for all orgs | 1.5 days |

Total ≈ **1 day (A) + 10.5 days (B)**.

Known follow-up (not in this plan): **K1**, sending the AI only the relevant knowledge instead of the truncated `additional_knowledge` (retrieval). B3.2 makes the Copilot safe without it.

---

## D. Decisions needed before starting

| # | Question | Recommendation |
|---|---|---|
| 1 | Is the GitHub repo `Sahilwagh03/lead-pilot-ai` private and only yours? | If yes, untrack only. If no, rewrite history (force-push) |
| 2 | Placeholder rows from the old PDF bug: mark `FAILED` or delete? | Mark `FAILED` |
| 3 | Minimum extracted text length | 50 characters |
| 4 | Copilot while a draft exists: block, or publish alongside with a rebase banner? | Block in v1 (B3.1) |
| 5 | Separate `COPILOT_MODEL` setting? | Yes, defaulting to `GEMINI_MODEL` |
| 6 | Should the Copilot also edit imported `knowledge_sources` rows? | No, playbook only in v1 |
| 7 | Legacy `knowledge_entries` table (no `organization_id`, unused by v2) | Leave untouched now; remove in a separate cleanup |
| 8 | Copilot chat retention | 90 days |
