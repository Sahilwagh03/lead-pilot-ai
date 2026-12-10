"""Lead import: AI column mapping / contact extraction, validation and the import run."""

import re
import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.models.base import utc_now
from app.models.lead import Lead, LeadSource, LeadStatus, LeadTemperature
from app.models.messaging import LeadCustomField
from app.models.phase3 import ContactImport, ContactImportRow, ImportStatus
from app.models.tag import Tag, TagAssignmentSource, TagCategory
from app.repositories.tag_repository import TagRepository
from app.services.ai.structured import AIUnavailable, generate_structured
from app.services.imports.parsers import ParsedSource
from app.services.messaging.phone import normalize_phone

TARGETS = ("name", "first_name", "last_name", "whatsapp_phone", "email", "tag", "custom_field", "ignore")
FIELD_TYPES = ("TEXT", "NUMBER", "DATE", "BOOLEAN")
SAMPLE_ROWS = 20
RUN_BATCH = 500


# ── AI schemas ───────────────────────────────────────────────────────────────


class ColumnSuggestion(BaseModel):
    column_index: int
    target: Literal["name", "first_name", "last_name", "whatsapp_phone", "email", "tag", "custom_field", "ignore"]
    custom_key: str | None = Field(None, description="snake_case key when target is custom_field, e.g. favourite_dish")
    custom_label: str | None = Field(None, description="Human label when target is custom_field, e.g. Favourite dish")
    field_type: Literal["TEXT", "NUMBER", "DATE", "BOOLEAN"] | None = None
    confidence: float = Field(0.5, ge=0, le=1)
    reason: str = ""


class MappingSuggestion(BaseModel):
    columns: list[ColumnSuggestion]
    default_country_code: str = Field("91", description="Digits only, used for numbers without a country code")
    notes: list[str] = Field(default_factory=list, description="Short plain-language notes for the user")
    segment_column_indexes: list[int] = Field(
        default_factory=list, description="Columns whose few distinct values look like customer segments (VIP, Regular...)"
    )


class ExtractedField(BaseModel):
    key: str
    value: str


class ExtractedContact(BaseModel):
    name: str | None = None
    phone: str
    email: str | None = None
    fields: list[ExtractedField] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    contacts: list[ExtractedContact]


MAPPING_SYSTEM = """You map columns of a customer list (exported from Excel, a POS/billing system, a Google Sheet or a CRM) to CRM fields for a WhatsApp marketing tool used by Indian businesses (agencies, restaurants, clinics, salons...).
Targets: name, first_name, last_name, whatsapp_phone (mobile/WhatsApp number), email, tag (a column of short segment labels), custom_field (anything else worth keeping: favourite dish, city, birthday, last visit, visit count, loyalty points...), ignore (serial numbers, internal ids, empty or irrelevant columns).
Headers may be in English, Hindi or Hinglish (e.g. naam, mobile no, janamdin). Pick exactly one whatsapp_phone column (the mobile number). Choose field_type DATE for dates (birthday, anniversary, last visit), NUMBER for counts/amounts, BOOLEAN for yes/no.
Use snake_case English custom_key values. Keep notes short and plain, e.g. "Numbers have no country code; assuming +91 (India)"."""

EXTRACTION_SYSTEM = """Extract customer contacts from the text (a typed list, notes, a document). Each contact needs a phone number.
Copy every phone number EXACTLY as written in the text; never invent, complete or reformat numbers. Skip entries without a phone number.
Put other details (city, favourite dish, birthday, notes) in fields with short snake_case keys."""


# ── Heuristic fallback ───────────────────────────────────────────────────────

_HEURISTICS: list[tuple[str, str]] = [
    (r"\b(whats\s*app|wa)\b|mobile|phone|contact\s*(no|number)?|cell|number|^no\.?$|फ़ोन|मोबाइल", "whatsapp_phone"),
    (r"e-?mail", "email"),
    (r"^first\s*name$|^fname$", "first_name"),
    (r"^last\s*name$|^surname$|^lname$", "last_name"),
    (r"name|naam|customer|client|नाम", "name"),
    (r"^(tag|tags|segment|category|type|group)s?$", "tag"),
    (r"^(s\.?\s*no\.?|sr\.?\s*no\.?|sl\.?\s*no\.?|#|id|serial)$", "ignore"),
]


def _snake(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:60] or "field"


def _guess_type(values: list[str]) -> str:
    vals = [v for v in values if v]
    if not vals:
        return "TEXT"
    if all(re.fullmatch(r"-?\d+(\.\d+)?", v) for v in vals):
        return "NUMBER"
    if all(parse_date(v) for v in vals):
        return "DATE"
    if all(v.lower() in ("yes", "no", "true", "false", "y", "n", "haan", "nahi") for v in vals):
        return "BOOLEAN"
    return "TEXT"


def heuristic_mapping(headers: list[str], samples: list[list[str]]) -> MappingSuggestion:
    cols: list[ColumnSuggestion] = []
    have_phone = False
    for i, header in enumerate(headers):
        h = header.strip().lower()
        values = [r[i] for r in samples if i < len(r)]
        target = None
        for pattern, tgt in _HEURISTICS:
            if re.search(pattern, h):
                target = tgt
                break
        if target == "whatsapp_phone":
            if have_phone:
                target = None
            have_phone = True
        if target is None and not have_phone and values and sum(bool(normalize_phone(v)) for v in values) >= max(1, len(values) // 2):
            target, have_phone = "whatsapp_phone", True
        if target is None:
            target = "custom_field" if any(values) else "ignore"
        col = ColumnSuggestion(column_index=i, target=target, confidence=0.6, reason="Matched by column name")  # type: ignore[arg-type]
        if target == "custom_field":
            col.custom_key, col.custom_label, col.field_type = _snake(header), header.strip()[:128], _guess_type(values)  # type: ignore[assignment]
        cols.append(col)
    notes = [] if have_phone else ["No phone column found. Pick the column with mobile numbers."]
    return MappingSuggestion(columns=cols, notes=notes)


# ── Suggest mapping / extract contacts ───────────────────────────────────────


async def suggest_mapping(headers: list[str], rows: list[list[str]]) -> tuple[MappingSuggestion, bool]:
    samples = rows[:SAMPLE_ROWS]
    table = "\n".join(
        [" | ".join(f"[{i}] {h}" for i, h in enumerate(headers))]
        + [" | ".join(r) for r in samples]
    )
    try:
        result = await generate_structured(
            MappingSuggestion, MAPPING_SYSTEM, f"Columns (index in brackets) and sample rows:\n{table}"
        )
        by_index = {c.column_index: c for c in result.columns if 0 <= c.column_index < len(headers)}
        fallback = heuristic_mapping(headers, samples)
        result.columns = [by_index.get(i, fallback.columns[i]) for i in range(len(headers))]
        for c in result.columns:
            if c.target == "custom_field":
                c.custom_key = _snake(c.custom_key or headers[c.column_index])
                c.custom_label = (c.custom_label or headers[c.column_index])[:128]
                c.field_type = c.field_type or "TEXT"
        result.default_country_code = re.sub(r"\D", "", result.default_country_code or "91")[:4] or "91"
        return result, True
    except AIUnavailable as exc:
        logger.info("Import mapping falling back to rules: %s", exc)
        return heuristic_mapping(headers, samples), False


async def extract_contacts(text: str) -> ParsedSource:
    """AI extraction for documents/free text. Phones must appear literally in the source."""
    digits_in_text = re.sub(r"\D", "", text)
    contacts: list[ExtractedContact] = []
    chunks = [text[i:i + 24_000] for i in range(0, len(text), 24_000)] or [text]
    for chunk in chunks[:10]:
        try:
            result = await generate_structured(ExtractionResult, EXTRACTION_SYSTEM, chunk, max_output_tokens=8000)
        except AIUnavailable:
            result = ExtractionResult(contacts=_regex_contacts(chunk))
        for c in result.contacts:
            digits = re.sub(r"\D", "", c.phone)
            if len(digits) >= 8 and digits in digits_in_text:
                contacts.append(c)
    keys: list[str] = []
    for c in contacts:
        for f in c.fields:
            k = _snake(f.key)
            if k not in keys:
                keys.append(k)
    headers = ["Name", "Phone", "Email"] + keys
    rows = [
        [c.name or "", c.phone, c.email or ""] + [next((f.value for f in c.fields if _snake(f.key) == k), "") for k in keys]
        for c in contacts
    ]
    return ParsedSource(kind="TXT", headers=headers, rows=rows)


def _regex_contacts(text: str) -> list[ExtractedContact]:
    out = []
    for line in text.splitlines():
        m = re.search(r"\+?\d[\d\s\-()]{7,}\d", line)
        if m:
            name = re.sub(r"[\-–:|,]+\s*$", "", line[: m.start()]).strip(" -–:|,")
            out.append(ExtractedContact(name=name or None, phone=m.group(0)))
    return out


# ── Value parsing ────────────────────────────────────────────────────────────

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%d %b", "%d %B")


def parse_date(value: str) -> str | None:
    v = (value or "").strip()
    if not v:
        return None
    v = v.split("T")[0].split(" 00:00")[0]
    for fmt in _DATE_FORMATS:
        try:
            d = datetime.strptime(v, fmt)
            if "%Y" not in fmt and "%y" not in fmt:
                d = d.replace(year=1900)  # birthdays without a year
            return d.date().isoformat()
        except ValueError:
            continue
    if re.fullmatch(r"\d{5}", v):  # Excel serial date
        try:
            return date.fromordinal(date(1899, 12, 30).toordinal() + int(v)).isoformat()
        except ValueError:
            return None
    return None


def convert_value(value: str, field_type: str) -> Any:
    if value is None or value == "":
        return None
    if field_type == "NUMBER":
        try:
            num = float(value.replace(",", ""))
            return int(num) if num.is_integer() else num
        except ValueError:
            return None
    if field_type == "DATE":
        return parse_date(value)
    if field_type == "BOOLEAN":
        return value.strip().lower() in ("yes", "true", "y", "1", "haan")
    return value[:500]


def normalize_row(raw: list[str], mapping: list[dict[str, Any]], country: str) -> tuple[dict[str, Any], list[str]]:
    out: dict[str, Any] = {"name": None, "whatsapp_phone": None, "email": None, "tags": [], "custom": {}}
    errors: list[str] = []
    first = last = None
    for col in mapping:
        i = col.get("column_index")
        if i is None or i >= len(raw):
            continue
        value = (raw[i] or "").strip()
        target = col.get("target")
        if not value or target == "ignore":
            continue
        if target == "name":
            out["name"] = value[:255]
        elif target == "first_name":
            first = value
        elif target == "last_name":
            last = value
        elif target == "whatsapp_phone":
            phone = normalize_phone(value, country)
            if phone:
                out["whatsapp_phone"] = phone
            else:
                errors.append(f"Invalid phone: {value}")
        elif target == "email":
            if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
                out["email"] = value[:255]
        elif target == "tag":
            out["tags"].extend(t.strip()[:50] for t in re.split(r"[,;/]", value) if t.strip())
        elif target == "custom_field" and col.get("custom_key"):
            converted = convert_value(value, col.get("field_type") or "TEXT")
            if converted is not None:
                out["custom"][col["custom_key"]] = converted
    if not out["name"] and (first or last):
        out["name"] = " ".join(p for p in (first, last) if p)[:255]
    if not out["whatsapp_phone"] and not errors:
        errors.append("No phone number")
    return out, errors


# ── Validation & run ─────────────────────────────────────────────────────────


async def store_parsed(session: AsyncSession, imp: ContactImport, parsed: ParsedSource) -> None:
    imp.headers = parsed.headers
    imp.total_rows = len(parsed.rows)
    await session.execute(delete(ContactImportRow).where(ContactImportRow.import_id == imp.id))
    session.add_all(
        ContactImportRow(import_id=imp.id, row_number=i + 1, raw=row, status="PENDING")
        for i, row in enumerate(parsed.rows)
    )
    await session.flush()


async def validate_rows(session: AsyncSession, imp: ContactImport) -> None:
    """Normalize every row with the current mapping and classify it."""
    rows = (await session.execute(
        select(ContactImportRow).where(ContactImportRow.import_id == imp.id).order_by(ContactImportRow.row_number)
    )).scalars().all()
    normalized_rows = []
    for row in rows:
        norm, errors = normalize_row(row.raw, imp.column_mapping, imp.default_country_code)
        normalized_rows.append((row, norm, errors))
    phones = [n["whatsapp_phone"] for _, n, _ in normalized_rows if n["whatsapp_phone"]]
    existing: dict[str, uuid.UUID] = {}
    for i in range(0, len(phones), 1000):
        res = await session.execute(
            select(Lead.whatsapp_phone, Lead.id).where(
                Lead.organization_id == imp.organization_id, Lead.whatsapp_phone.in_(phones[i:i + 1000])
            )
        )
        existing.update({p: lid for p, lid in res.all()})
    seen: set[str] = set()
    counts = {"VALID": 0, "INVALID": 0, "DUPLICATE_IN_FILE": 0, "EXISTING_LEAD": 0}
    for row, norm, errors in normalized_rows:
        phone = norm["whatsapp_phone"]
        if errors or not phone:
            status = "INVALID"
        elif phone in seen:
            status = "DUPLICATE_IN_FILE"
        elif phone in existing:
            status = "EXISTING_LEAD"
            row.lead_id = existing[phone]
        else:
            status = "VALID"
        if phone:
            seen.add(phone)
        row.normalized, row.errors, row.status = norm, errors or None, status
        counts[status] += 1
    imp.valid_rows = counts["VALID"]
    imp.invalid_rows = counts["INVALID"]
    imp.duplicate_rows = counts["DUPLICATE_IN_FILE"]
    imp.existing_rows = counts["EXISTING_LEAD"]
    await session.flush()


async def _tag(session: AsyncSession, name: str, org_id: uuid.UUID, cache: dict[str, uuid.UUID]) -> uuid.UUID:
    """Find or create a segment tag for this workspace (tag names are globally unique)."""
    key = name.strip().lower()
    if key in cache:
        return cache[key]
    clean = name.strip()[:56]
    found = (await session.execute(select(Tag).where(func.lower(Tag.name) == clean.lower()))).scalars().first()
    if found is not None and found.organization_id not in (None, org_id):
        clean = f"{clean} #{str(org_id)[:6]}"
        found = (await session.execute(select(Tag).where(func.lower(Tag.name) == clean.lower()))).scalars().first()
    if found is None:
        found = Tag(name=clean, category=TagCategory.CUSTOM, organization_id=org_id, color="#0EA5E9")
        session.add(found)
        await session.flush()
    cache[key] = found.id
    return found.id


async def _register_custom_fields(session: AsyncSession, imp: ContactImport) -> None:
    existing = set((await session.execute(
        select(LeadCustomField.key).where(LeadCustomField.organization_id == imp.organization_id)
    )).scalars().all())
    for col in imp.column_mapping:
        key = col.get("custom_key")
        if col.get("target") == "custom_field" and key and key not in existing:
            session.add(LeadCustomField(
                organization_id=imp.organization_id,
                key=key,
                label=(col.get("custom_label") or key)[:128],
                field_type=col.get("field_type") or "TEXT",
                created_from_import_id=imp.id,
            ))
            existing.add(key)
    await session.flush()


async def run_import(session: AsyncSession, imp: ContactImport) -> None:
    """Create/update leads in batches; commits between batches."""
    await _register_custom_fields(session, imp)
    tag_cache: dict[str, uuid.UUID] = {}
    base_tag_ids = []
    if imp.import_tag_id:
        base_tag_ids.append(imp.import_tag_id)
    for name in imp.tags_to_apply or []:
        base_tag_ids.append(await _tag(session, name, imp.organization_id, tag_cache))
    await session.commit()

    statuses = ["VALID"] + ([] if imp.duplicate_policy == "SKIP" else ["EXISTING_LEAD"])
    temperature = LeadTemperature(imp.temperature) if imp.temperature else LeadTemperature.UNCLASSIFIED
    tag_repo = TagRepository(session)
    offset = 0
    while True:
        rows = (await session.execute(
            select(ContactImportRow)
            .where(ContactImportRow.import_id == imp.id, ContactImportRow.status.in_(statuses))
            .order_by(ContactImportRow.row_number)
            .limit(RUN_BATCH).offset(offset)
        )).scalars().all()
        if not rows:
            break
        offset += len(rows)
        for row in rows:
            n = row.normalized or {}
            lead = None
            if row.status == "EXISTING_LEAD" and row.lead_id:
                lead = await session.get(Lead, row.lead_id)
            if lead is None:
                lead = Lead(
                    organization_id=imp.organization_id,
                    whatsapp_phone=n["whatsapp_phone"],
                    name=n.get("name"),
                    email=n.get("email"),
                    source=LeadSource.IMPORT,
                    current_status=LeadStatus.NEW,
                    temperature=temperature,
                    lead_score=0,
                    custom_fields=n.get("custom") or {},
                    consent_source="IMPORT_ATTESTED",
                    consent_at=imp.consent_confirmed_at,
                    import_id=imp.id,
                )
                session.add(lead)
                await session.flush()
                imp.created_count += 1
            else:
                overwrite = imp.duplicate_policy == "OVERWRITE"
                for attr in ("name", "email"):
                    if n.get(attr) and (overwrite or not getattr(lead, attr)):
                        setattr(lead, attr, n[attr])
                merged = dict(lead.custom_fields or {})
                for k, v in (n.get("custom") or {}).items():
                    if overwrite or merged.get(k) in (None, ""):
                        merged[k] = v
                lead.custom_fields = merged
                if not lead.consent_source:
                    lead.consent_source, lead.consent_at = "IMPORT_ATTESTED", imp.consent_confirmed_at
                imp.updated_count += 1
            row.lead_id = lead.id
            tag_ids = list(base_tag_ids)
            for name in n.get("tags") or []:
                tag_ids.append(await _tag(session, name, imp.organization_id, tag_cache))
            for tid in dict.fromkeys(tag_ids):
                await tag_repo.assign_tag(lead.id, tid, TagAssignmentSource.RULE, imp.consent_confirmed_by)
        await session.commit()
    imp.status = ImportStatus.COMPLETED
    imp.completed_at = utc_now()
    await session.commit()


async def purge_old_rows(session: AsyncSession, days: int = 30) -> int:
    """Delete parsed rows of imports finished more than `days` ago (raw customer data retention)."""
    from datetime import timedelta

    cutoff = utc_now() - timedelta(days=days)
    old_ids = select(ContactImport.id).where(ContactImport.completed_at.is_not(None), ContactImport.completed_at < cutoff)
    res = await session.execute(delete(ContactImportRow).where(ContactImportRow.import_id.in_(old_ids)))
    return res.rowcount or 0


async def import_counts_by_status(session: AsyncSession, import_id: uuid.UUID) -> dict[str, int]:
    res = await session.execute(
        select(ContactImportRow.status, func.count()).where(ContactImportRow.import_id == import_id).group_by(ContactImportRow.status)
    )
    return {s: c for s, c in res.all()}
