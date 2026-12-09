# Knowledge File Storage: How It Works Today & Production Fix Plan

> Status: **Plan, for review.** Nothing changed yet.
> Order: this lands **before** the AI Copilot work (`AI_COPILOT_PLAYBOOK_EDITING.md`).
> Decision: **database-only.** We keep the extracted text in Postgres and **do not store uploaded files** anywhere (no disk, no S3/R2).

---

## 1. How it works today

There are four ways to add knowledge (all in `backend/app/api/v1/knowledge_import.py`):

| Import | Endpoint | Writes a file to disk? | Writes text to DB? |
|---|---|---|---|
| Paste text | `POST /knowledge-import/text` | No | Yes, `knowledge_sources.extracted_content` |
| Website crawl | `POST /knowledge-import/website` | **Yes**: `uploads/{org_id}/{host}-{timestamp}.md` (`website_import.py:380`) | Yes, the full compiled markdown (up to 200 KB) |
| Portfolio / Drive link | `POST /knowledge-import/portfolio` | No | Yes |
| File upload (.txt .md .json .csv .pdf .docx) | `POST /knowledge-import/file` | **Yes**: `uploads/{org_id}/{uuid}{ext}` (`document_import.py:44`) | Yes, the extracted text |

Then:
- The DB row stores the **disk path** in `knowledge_sources.file_reference`.
- Website imports (and "Populate playbook") append the markdown into the playbook draft's `additional_knowledge`. That is the text the sales AI uses.
- "Download .md" (`GET /knowledge-import/{id}/markdown`) is built from `extracted_content` in the **database**, not from the file.

### Key finding: nothing ever reads the files back
`file_reference` is only **written**. Download, populate-playbook and the AI prompt all use `extracted_content` (DB) or the playbook. The `uploads/` folder is a write-only copy that adds risk and no functionality.

---

## 2. Decision: store text only, no files

**Why it's enough**
- Every consumer already reads the DB text.
- Website `.md` files are exact duplicates of `extracted_content`.
- For uploaded PDF and DOCX files the owner already has the original on their own machine. The download offered is the extracted text (`.md`).

**What we give up (accepted)**
- We can't re-extract old uploads with a better parser later. The owner re-uploads the file if needed.
- We can't preview the original formatted PDF in the app.

**Consequence:** the extracted text is now the **only copy**, so extraction quality must be checked at upload time (§4.2). We never save junk or placeholder text as knowledge.

### Playbook versions and rollback are unaffected
- Every `business_playbook_versions` row is a full snapshot in the DB, including `additional_knowledge` (where imported text ends up).
- `rollback_to_version` only changes which version is `PUBLISHED`/active. It never touches files or `knowledge_sources`.
- Deleting a knowledge source later does **not** change any playbook version. Old versions keep their text and can still be rolled back to.

---

## 3. Problems to fix

### Production-breaking
| # | Problem | Effect |
|---|---|---|
| P1 | Files are written to the **container's local disk** (`./uploads`) | Works locally only because docker-compose bind-mounts `./backend:/app`. In production files vanish on redeploy and differ per replica. **Fix: stop writing files.** |
| P2 | `file_reference` stores an absolute server path and is returned by the API (`KnowledgeSourceResponse.file_reference`) | Leaks server layout. **Fix: stop returning it, then drop the column.** |
| P3 | **PDF extraction silently fails**: `pypdf` isn't installed in the image (verified: `ModuleNotFoundError`) | A PDF upload stores the placeholder "[PDF Document … requires pypdf.]" as knowledge. |
| P4 | **DOCX is never extracted** (a stub) | Same as P3 for Word files. |

### Security / data hygiene
| # | Problem | Effect |
|---|---|---|
| S1 | **`backend/uploads/` is committed to git** and pushed to `origin` (commits `7a555d7`, `36c8784`) | Customer business data is in the repo and its history. |
| S2 | No `.dockerignore`, and the Dockerfile does `COPY . /app` | Images contain all uploads, plus `.env` if it's present in `backend/`. |
| S3 | No delete flow for knowledge sources | Rows are never removed, so you can't honour "delete my data". |
| S4 | The whole upload is read into memory before the size check | A large request is fully buffered before it's rejected. |

### Related (not storage, flagged for later)
| # | Problem | Effect |
|---|---|---|
| K1 | Up to 200 KB of crawled markdown is appended to `additional_knowledge`, but the prompt compiler **truncates it to 3,000–6,000 characters** (`compiler.py:114`) | Most website knowledge never reaches the AI. To be handled with the Copilot or a later retrieval (RAG) step, not here. |

---

## 4. Target design

### 4.1 Principle
- **Postgres is the only store for knowledge.** `knowledge_sources.extracted_content` (text column) holds the content. There's no filesystem or object storage dependency, so it's stateless and safe for multiple replicas and redeploys.

### 4.2 Upload flow (new)
1. Validate extension **and real content** (magic bytes: `%PDF` for PDF, the zip header plus `word/document.xml` for DOCX). Reject mismatches.
2. Read with the 10 MB cap enforced while reading (stop as soon as it's exceeded).
3. Extract text **in memory** (no file is written):
   - `.txt .md .json .csv`: decode UTF-8, falling back to Latin-1 (as today).
   - `.pdf`: **`pypdf`** (add to dependencies).
   - `.docx`: **`python-docx`** (add to dependencies): paragraphs plus table cells.
4. **Quality check:** after `strip()`, if the text is empty or too short (e.g. < 50 chars), **don't create a knowledge source**. Return `400` with a clear reason, e.g.:
   - "This PDF has no selectable text (it looks scanned). Upload a text-based PDF or paste the content."
   - "This file is empty."

   No placeholder text is ever stored.
5. Compute `sha256` of the **extracted text**. If the same org already has a source with the same checksum, return the existing one ("already imported").
6. Normalise the text (collapse 3+ blank lines, strip NUL characters, which Postgres rejects). Cap it at the same 200 KB limit the website import uses.
7. Save the `KnowledgeSource` row: `extracted_content`, `original_filename`, `mime_type`, `content_checksum`, `source_metadata.file_size`, status `EXTRACTED`.

### 4.3 Website crawl
- **Stop writing the `.md` file.** `crawl_and_compile_markdown` returns the markdown only. Remove `UPLOAD_ROOT`, the `os.makedirs` and `open()` calls, and the `saved_path` return value.
- Store it in `extracted_content` only (as today). "Download .md" keeps working unchanged.

### 4.4 Download
- The existing `GET /knowledge-import/{id}/markdown` already serves `extracted_content`. It's used for **every** source type, including uploaded PDF/DOCX (downloaded as `<original-name>.md`).
- No "download original" endpoint.

### 4.5 Delete
- New `DELETE /knowledge-import/{id}`: org-scoped, same roles as import (Owner/Admin/Manager). It deletes the DB row only.
- It **does not** remove text already merged into the playbook. That lives in versioned playbook snapshots and is changed through a normal playbook edit (later: via the Copilot). The UI confirm dialog says so.
- Org deletion already cascades (`ondelete="CASCADE"` on `organization_id`).

### 4.6 Data model changes (`knowledge_sources`)
| Column | Change |
|---|---|
| `content_checksum` | **new** `varchar(64)` nullable, indexed with `organization_id`: duplicate detection |
| `file_reference` | **dropped** (no longer written or returned) |

API response (`KnowledgeSourceResponse`): remove `file_reference`. `original_filename`, `mime_type` and `source_metadata.file_size` stay for display.

---

## 5. Migration of existing data

1. **Alembic `015_knowledge_text_only`**:
   - Add `content_checksum` and backfill it as `sha256(extracted_content)` for existing rows (in Python, inside the migration).
   - Drop `file_reference`.
   - Optional cleanup: rows whose `extracted_content` starts with `[PDF Document:`, `[DOCX Document:` or `[Empty or unreadable content` hold placeholder text from the old bug. Mark them `FAILED` (or list them in the migration log) so the owner can re-upload.
2. **Local files:** `backend/uploads/` (2.7 MB, all website `.md` duplicates of DB text) can simply be deleted from disk after the migration. Nothing reads them.

No data is lost: all content is already in `extracted_content`.

---

## 6. Repo / image hygiene (do first, it's quick)

1. Add `backend/uploads/` to `.gitignore`.
2. `git rm -r --cached backend/uploads`. This removes the files from the repo going forward while keeping them on disk until you delete them.
3. **History:** the files are still in past commits on GitHub. If the repo is private and only you have access, leaving the history alone is acceptable. If it's public or shared, rewrite it with `git filter-repo --path backend/uploads --invert-paths` and force-push. That's destructive, so it's your decision.
4. Add `backend/.dockerignore`: `.env`, `uploads/`, `.venv`, `__pycache__`, `tests/`, `*.log`, `leadpilot_backend.egg-info`.
5. No new docker-compose volume is needed (nothing is written to disk any more).

---

## 7. Frontend changes (small)
- `types/api.ts`: remove `file_reference`.
- Knowledge sources list: a **Download .md** action for every source, and **Delete** with a confirm dialog: "This removes the source from your library. Knowledge already added to your playbook stays until you edit the playbook."
- Upload: show the server's error message for scanned or empty files (already handled by `extractApiErrorMessage`), and an "Already imported" toast for duplicates.

---

## 8. Files to change

**Backend**
- `app/services/knowledge/document_import.py`: in-memory extraction, magic-byte check, pypdf and python-docx, quality check, checksum, no file write, no placeholders
- `app/services/knowledge/website_import.py`: remove the file write and `UPLOAD_ROOT`; return markdown only
- `app/api/v1/knowledge_import.py`: updated `/file` and `/website` handlers, duplicate check, `DELETE /{id}`
- `app/models/knowledge_source.py`: add `content_checksum`, remove `file_reference`
- `alembic/versions/015_knowledge_text_only.py` (new)
- `app/schemas/knowledge_import.py`: remove `file_reference`
- `pyproject.toml`: `pypdf`, `python-docx`
- `backend/.dockerignore` (new), `.gitignore`
- `Design.md`: knowledge storage section ("text-only in Postgres")

**Frontend**
- `src/types/api.ts`, knowledge sources UI (download .md for all, delete, duplicate and error messages)

---

## 9. Testing
- Extraction: a real text PDF (text extracted); a scanned PDF (400, nothing saved); a DOCX with a table (table text included); UTF-8 and Latin-1 `.txt`; an empty file (400).
- Validation: a `.pdf` that isn't really a PDF is rejected; an 11 MB file is rejected without being fully buffered.
- Duplicates: uploading the same file twice gives one source.
- Website import: no file appears under `uploads/`; download .md and populate-playbook work as before.
- Delete: the row is gone; playbook versions are unchanged; rollback still works.
- Migration: run on the current DB. `content_checksum` is filled, `file_reference` is gone, placeholder rows are flagged.
- Production simulation: run the API container **without** the `./backend` bind mount and confirm import, download, delete and the AI reply all work.

---

## 10. Rollout order
1. **Hygiene (§6)**: gitignore, untrack uploads, dockerignore. About 15 minutes, no behaviour change.
2. **Extraction fix**: `pypdf`, `python-docx`, quality check, no placeholders.
3. **Stop writing files** (website and upload) and remove `file_reference` from the API.
4. **Migration 015 + delete endpoint + UI.**
5. Delete `backend/uploads/` locally.

Effort: **about 1 day.** No production infrastructure to set up. Then the Copilot work starts on top of it.

---

## 11. Decisions needed
1. **Git history (S1):** is `Sahilwagh03/lead-pilot-ai` private and only yours? If yes, untracking is enough; otherwise, rewrite the history with a force-push.
2. **Placeholder rows from the old PDF bug:** mark them `FAILED` (recommended), or delete them?
3. **Minimum text length** for the quality check: 50 characters is proposed.
