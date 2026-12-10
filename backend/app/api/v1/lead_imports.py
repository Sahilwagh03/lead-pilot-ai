"""Lead import API: upload / link / paste → AI mapping → review → consent → import."""

import csv
import io
import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.playbook import _resolve_authorized_org_id
from app.core.config import settings
from app.core.database import get_db_session
from app.core.exceptions import BadRequestException, NotFoundException
from app.dependencies.auth import ensure_org_record_access, require_authenticated
from app.jobs.types import JobType
from app.models.base import utc_now
from app.models.organization import OrganizationRole
from app.models.phase3 import ContactImport, ContactImportRow, ImportStatus
from app.models.tag import Tag, TagCategory
from app.models.user import User
from app.repositories.job_repository import JobRepository
from app.services.imports.parsers import MAX_TEXT_CHARS, ParsedSource, fetch_url, parse_bytes
from app.services.imports.service import TARGETS, store_parsed, validate_rows

router = APIRouter(prefix="/leads/imports", tags=["Lead Import"])
IMPORTERS = [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER]


def _require_enabled() -> None:
    if not settings.LEAD_IMPORT_ENABLED:
        raise NotFoundException("Lead import is not enabled on this server.")


class ImportResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    source_type: str
    name: str | None
    file_name: str | None
    source_url: str | None
    file_kind: str
    status: str
    headers: list[str]
    column_mapping: list[dict[str, Any]]
    ai_suggestions: dict[str, Any] | None
    default_country_code: str
    duplicate_policy: str
    tags_to_apply: list[str]
    temperature: str | None
    total_rows: int
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    existing_rows: int
    created_count: int
    updated_count: int
    import_tag_id: uuid.UUID | None
    error: str | None
    consent_confirmed_at: datetime | None
    created_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


async def _start(db: AsyncSession, org_id: uuid.UUID, user: User, parsed: ParsedSource, **fields: Any) -> ContactImport:
    imp = ContactImport(organization_id=org_id, file_kind=parsed.kind, status=ImportStatus.PARSING,
                        created_by=user.id, headers=[], column_mapping=[], tags_to_apply=[], **fields)
    db.add(imp)
    await db.flush()
    if parsed.is_table:
        await store_parsed(db, imp, parsed)
    else:
        if not (parsed.text or "").strip():
            raise BadRequestException("No text found to import.")
        imp.source_text = parsed.text
    await JobRepository(db).enqueue(JobType.LEAD_IMPORT_PARSE, {"import_id": str(imp.id)}, max_attempts=2)
    await db.commit()
    await db.refresh(imp)
    return imp


@router.post("/file", response_model=ImportResponse, status_code=201)
async def import_file(
    file: UploadFile = File(...),
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> ContactImport:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db, required_roles=IMPORTERS)
    max_bytes = settings.LEAD_IMPORT_MAX_FILE_MB * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise BadRequestException(f"File is larger than {settings.LEAD_IMPORT_MAX_FILE_MB} MB.")
    if not data:
        raise BadRequestException("The file is empty.")
    parsed = parse_bytes(data, file.filename or "")
    return await _start(db, org_id, current_user, parsed, source_type="FILE", file_name=(file.filename or "upload")[:255])


class UrlImportRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2000)


@router.post("/url", response_model=ImportResponse, status_code=201)
async def import_url(
    payload: UrlImportRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> ContactImport:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db, required_roles=IMPORTERS)
    data, name, kind = await fetch_url(payload.url, settings.LEAD_IMPORT_MAX_FILE_MB * 1024 * 1024)
    parsed = parse_bytes(data, name)
    if kind:
        parsed.kind = kind
    return await _start(db, org_id, current_user, parsed, source_type="URL", source_url=payload.url, file_name=name[:255])


class TextImportRequest(BaseModel):
    text: str = Field(..., min_length=5, max_length=MAX_TEXT_CHARS)


@router.post("/text", response_model=ImportResponse, status_code=201)
async def import_text(
    payload: TextImportRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> ContactImport:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db, required_roles=IMPORTERS)
    parsed = parse_bytes(payload.text.encode("utf-8"), "pasted.txt")
    return await _start(db, org_id, current_user, parsed, source_type="TEXT", file_name="Pasted list")


async def _get(db: AsyncSession, import_id: uuid.UUID, user: User) -> ContactImport:
    imp = await db.get(ContactImport, import_id)
    if not imp:
        raise NotFoundException("Import not found")
    await ensure_org_record_access(imp.organization_id, user, db)
    return imp


@router.get("", response_model=list[ImportResponse])
async def list_imports(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> list[ContactImport]:
    _require_enabled()
    org_id = await _resolve_authorized_org_id(organization_id, current_user, db)
    res = await db.execute(
        select(ContactImport).where(ContactImport.organization_id == org_id).order_by(ContactImport.created_at.desc()).limit(50)
    )
    return list(res.scalars().all())


@router.get("/{import_id}", response_model=ImportResponse)
async def get_import(
    import_id: uuid.UUID,
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> ContactImport:
    return await _get(db, import_id, current_user)


class MappingColumn(BaseModel):
    column_index: int = Field(..., ge=0)
    target: Literal["name", "first_name", "last_name", "whatsapp_phone", "email", "tag", "custom_field", "ignore"]
    custom_key: str | None = Field(None, max_length=60, pattern=r"^[a-z0-9_]+$")
    custom_label: str | None = Field(None, max_length=128)
    field_type: Literal["TEXT", "NUMBER", "DATE", "BOOLEAN"] | None = None


class MappingUpdate(BaseModel):
    columns: list[MappingColumn]
    default_country_code: str = Field("91", pattern=r"^\d{1,4}$")


@router.put("/{import_id}/mapping", response_model=ImportResponse)
async def update_mapping(
    import_id: uuid.UUID,
    payload: MappingUpdate,
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> ContactImport:
    imp = await _get(db, import_id, current_user)
    if imp.status not in (ImportStatus.NEEDS_MAPPING, ImportStatus.READY):
        raise BadRequestException("This import can no longer be changed.")
    if sum(1 for c in payload.columns if c.target == "whatsapp_phone") != 1:
        raise BadRequestException("Choose exactly one WhatsApp number column.")
    for c in payload.columns:
        if c.target == "custom_field" and not c.custom_key:
            raise BadRequestException("Custom fields need a key.")
    imp.column_mapping = [c.model_dump() for c in payload.columns if c.column_index < len(imp.headers)]
    imp.default_country_code = payload.default_country_code
    await validate_rows(db, imp)
    imp.status = ImportStatus.READY
    await db.commit()
    await db.refresh(imp)
    return imp


@router.get("/{import_id}/rows")
async def list_rows(
    import_id: uuid.UUID,
    status: str | None = Query(None),
    format: str | None = Query(None, pattern="^csv$"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> Any:
    imp = await _get(db, import_id, current_user)
    query = select(ContactImportRow).where(ContactImportRow.import_id == imp.id)
    if status:
        query = query.where(ContactImportRow.status == status)
    if format == "csv":
        rows = (await db.execute(query.order_by(ContactImportRow.row_number))).scalars().all()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Row", *imp.headers, "Problem"])
        for r in rows:
            writer.writerow([r.row_number, *r.raw, "; ".join(r.errors or [])])
        return Response(
            content=buf.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="import-{status or "rows"}.csv"'},
        )
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(ContactImportRow.row_number).limit(limit).offset(offset))).scalars().all()
    return {
        "total": total,
        "items": [
            {"row_number": r.row_number, "raw": r.raw, "normalized": r.normalized, "status": r.status, "errors": r.errors}
            for r in rows
        ],
    }


class RunRequest(BaseModel):
    consent_confirmed: bool
    name: str = Field(min_length=1, max_length=120)
    tags: list[str] = Field(default_factory=list, max_length=10)
    duplicate_policy: Literal["SKIP", "UPDATE_EMPTY_FIELDS", "OVERWRITE"] = "UPDATE_EMPTY_FIELDS"
    temperature: Literal["HOT", "WARM", "COLD", "UNCLASSIFIED"] | None = None


@router.post("/{import_id}/run", response_model=ImportResponse)
async def run(
    import_id: uuid.UUID,
    payload: RunRequest,
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> ContactImport:
    imp = await _get(db, import_id, current_user)
    await _resolve_authorized_org_id(imp.organization_id, current_user, db, required_roles=IMPORTERS)
    if imp.status != ImportStatus.READY:
        raise BadRequestException("Review the columns before importing.")
    name = payload.name.strip()
    if not name:
        raise BadRequestException("Give this list a name so you can pick it for a broadcast later.")
    if not payload.consent_confirmed:
        raise BadRequestException("Please confirm these customers agreed to receive WhatsApp messages from your business.")
    if imp.valid_rows + (0 if payload.duplicate_policy == "SKIP" else imp.existing_rows) == 0:
        raise BadRequestException("There are no rows to import.")
    imp.name = name
    imp.consent_confirmed_by = current_user.id
    imp.consent_confirmed_at = utc_now()
    imp.tags_to_apply = [t.strip()[:50] for t in payload.tags if t.strip()]
    imp.duplicate_policy = payload.duplicate_policy
    imp.temperature = payload.temperature
    # Tag names are unique across workspaces, so keep a short id suffix.
    tag = Tag(
        name=f"List: {name[:48]} #{str(imp.id)[:4]}"[:64],
        category=TagCategory.CUSTOM,
        organization_id=imp.organization_id,
        color="#6366F1",
        description=f"Contacts imported in the list \"{name}\" ({imp.file_name or 'pasted list'})",
    )
    db.add(tag)
    await db.flush()
    imp.import_tag_id = tag.id
    imp.status = ImportStatus.IMPORTING
    await JobRepository(db).enqueue(JobType.LEAD_IMPORT_RUN, {"import_id": str(imp.id)}, max_attempts=3)
    await db.commit()
    await db.refresh(imp)
    return imp


@router.post("/{import_id}/cancel", response_model=ImportResponse)
async def cancel(
    import_id: uuid.UUID,
    current_user: User = Depends(require_authenticated),
    db: AsyncSession = Depends(get_db_session),
) -> ContactImport:
    imp = await _get(db, import_id, current_user)
    if imp.status in (ImportStatus.COMPLETED, ImportStatus.IMPORTING):
        raise BadRequestException("This import already ran.")
    imp.status = ImportStatus.CANCELLED
    await db.commit()
    await db.refresh(imp)
    return imp


@router.get("/meta/targets")
async def targets() -> dict:
    return {"targets": list(TARGETS)}
