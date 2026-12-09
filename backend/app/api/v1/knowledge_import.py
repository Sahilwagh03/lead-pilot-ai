"""Knowledge import REST APIs for text, documents, and website URLs."""

import hashlib
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import NotFoundException
from app.dependencies.auth import require_authenticated
from app.models.audit_log import AuditLog
from app.models.knowledge_source import (
    KnowledgeExtractionStatus,
    KnowledgeSource,
    KnowledgeSourceType,
)
from app.models.organization import OrganizationRole
from app.models.user import User
from app.schemas.knowledge_import import (
    KnowledgeSourceResponse,
    PortfolioImportRequest,
    TextImportRequest,
    WebsiteImportRequest,
)
from app.services.ai.onboarding_assistant import OnboardingAssistantService
from app.services.knowledge.document_import import DocumentImportService, _sha256
from app.services.knowledge.drive_import import DriveImportService
from app.services.knowledge.website_import import WebsiteImportService
from app.services.playbook.service import PlaybookService
from app.api.v1.playbook import _resolve_authorized_org_id

router = APIRouter(prefix="/knowledge/import", tags=["Knowledge Imports"])


async def _find_duplicate(
    session: AsyncSession,
    organization_id: uuid.UUID,
    checksum: str,
) -> KnowledgeSource | None:
    """Return existing source with same checksum for the org, or None."""
    result = await session.execute(
        select(KnowledgeSource).where(
            KnowledgeSource.organization_id == organization_id,
            KnowledgeSource.content_checksum == checksum,
        )
    )
    return result.scalar_one_or_none()


def _source_to_response(source: KnowledgeSource, duplicate: bool = False) -> KnowledgeSourceResponse:
    r = KnowledgeSourceResponse.model_validate(source)
    r.duplicate = duplicate
    return r


@router.post("/text", response_model=KnowledgeSourceResponse, status_code=status.HTTP_201_CREATED)
async def import_text(
    payload: TextImportRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> KnowledgeSourceResponse:
    """Import raw text or Markdown company knowledge into the organization's library."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )

    checksum = _sha256(payload.content)
    existing = await _find_duplicate(session, target_org_id, checksum)
    if existing:
        return _source_to_response(existing, duplicate=True)

    source = KnowledgeSource(
        organization_id=target_org_id,
        source_type=KnowledgeSourceType.TEXT,
        title=payload.title,
        extracted_content=payload.content,
        extraction_status=KnowledgeExtractionStatus.EXTRACTED,
        content_checksum=checksum,
        source_metadata={"character_count": len(payload.content), "imported_by": str(current_user.id)},
    )
    session.add(source)
    await session.commit()
    await session.refresh(source)
    return _source_to_response(source)


@router.post("/website", response_model=KnowledgeSourceResponse, status_code=status.HTTP_201_CREATED)
async def import_website(
    payload: WebsiteImportRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> KnowledgeSourceResponse:
    """Crawl a public business website, compile Markdown, and extract structured data into the Playbook."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )

    root_title, compiled_md, crawled_pages, content_checksum = (
        await WebsiteImportService.crawl_and_compile_markdown(
            url=payload.url,
            organization_id=target_org_id,
            max_pages=payload.max_pages,
            max_depth=payload.max_depth,
        )
    )

    existing = await _find_duplicate(session, target_org_id, content_checksum)
    if existing:
        return _source_to_response(existing, duplicate=True)

    source_title = payload.title or root_title or "Website Import"

    playbook_sync: dict = {"status": "skipped"}
    extraction_notes: list[str] = []

    if payload.auto_populate_playbook:
        extracted_draft, extraction_notes = await OnboardingAssistantService.extract_playbook_from_website_markdown(
            compiled_md=compiled_md,
            website_url=payload.url,
            root_title=source_title,
        )
        pb_service = PlaybookService(session)
        _, playbook_sync = await pb_service.merge_extracted_into_draft(
            organization_id=target_org_id,
            extracted=extracted_draft,
            knowledge_section=(source_title, compiled_md),
            user_id=current_user.id,
            replace_services=True,
        )

    source = KnowledgeSource(
        organization_id=target_org_id,
        source_type=KnowledgeSourceType.WEBSITE,
        title=source_title[:255],
        source_url=payload.url,
        original_filename=None,
        mime_type="text/markdown",
        extracted_content=compiled_md,
        extraction_status=KnowledgeExtractionStatus.EXTRACTED,
        content_checksum=content_checksum,
        source_metadata={
            "character_count": len(compiled_md),
            "pages_count": len(crawled_pages),
            "pages_crawled": [
                {"url": p.url, "title": p.title, "chars": len(p.markdown)}
                for p in crawled_pages
            ],
            "playbook_sync": playbook_sync,
            "extraction_notes": extraction_notes,
            "imported_by": str(current_user.id),
        },
    )
    session.add(source)
    await session.commit()
    await session.refresh(source)
    return _source_to_response(source)


@router.post("/{source_id}/populate-playbook", response_model=KnowledgeSourceResponse)
async def populate_playbook_from_source(
    source_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> KnowledgeSourceResponse:
    """Extract structured data from an imported knowledge source into the Playbook draft."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    source = (
        await session.execute(
            select(KnowledgeSource).where(
                KnowledgeSource.id == source_id,
                KnowledgeSource.organization_id == target_org_id,
            )
        )
    ).scalar_one_or_none()
    if not source:
        raise NotFoundException("Knowledge source not found")

    extracted_draft, extraction_notes = await OnboardingAssistantService.extract_playbook_from_website_markdown(
        compiled_md=source.extracted_content,
        website_url=source.source_url or "",
        root_title=source.title,
    )
    pb_service = PlaybookService(session)
    _, playbook_sync = await pb_service.merge_extracted_into_draft(
        organization_id=target_org_id,
        extracted=extracted_draft,
        knowledge_section=(source.title, source.extracted_content),
        user_id=current_user.id,
        replace_services=True,
    )

    updated_meta = dict(source.source_metadata or {})
    updated_meta["playbook_sync"] = playbook_sync
    updated_meta["extraction_notes"] = extraction_notes
    source.source_metadata = updated_meta
    await session.commit()
    await session.refresh(source)
    return _source_to_response(source)


@router.post("/portfolio", response_model=KnowledgeSourceResponse, status_code=status.HTTP_201_CREATED)
async def import_portfolio_link(
    payload: PortfolioImportRequest,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> KnowledgeSourceResponse:
    """Process a Google Drive or portfolio link and add it to Playbook portfolio_items."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )

    work_item, compiled_md, drive_meta = await DriveImportService.process_portfolio_link(
        url=payload.url,
        title=payload.title,
        service_name=payload.service_name,
        notes=payload.notes,
    )

    checksum = hashlib.sha256(compiled_md.encode("utf-8")).hexdigest()
    existing = await _find_duplicate(session, target_org_id, checksum)
    if existing:
        return _source_to_response(existing, duplicate=True)

    playbook_sync: dict = {"status": "skipped"}
    if payload.auto_populate_playbook:
        from app.schemas.playbook import PlaybookDraftUpdate
        pb_service = PlaybookService(session)
        _, playbook_sync = await pb_service.merge_extracted_into_draft(
            organization_id=target_org_id,
            extracted=PlaybookDraftUpdate(portfolio_items=[work_item]),
            user_id=current_user.id,
        )

    source = KnowledgeSource(
        organization_id=target_org_id,
        source_type=KnowledgeSourceType.WEBSITE,
        title=work_item.title[:255],
        source_url=work_item.drive_url,
        mime_type="text/markdown",
        extracted_content=compiled_md,
        extraction_status=KnowledgeExtractionStatus.EXTRACTED,
        content_checksum=checksum,
        source_metadata={
            **drive_meta,
            "portfolio_item": work_item.model_dump(),
            "playbook_sync": playbook_sync,
            "imported_by": str(current_user.id),
        },
    )
    session.add(source)
    await session.commit()
    await session.refresh(source)
    return _source_to_response(source)


@router.get("/sources", response_model=list[KnowledgeSourceResponse])
async def list_knowledge_sources(
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> list[KnowledgeSourceResponse]:
    """List imported knowledge sources for the organization."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    sources = (
        await session.execute(
            select(KnowledgeSource)
            .where(KnowledgeSource.organization_id == target_org_id)
            .order_by(desc(KnowledgeSource.created_at))
            .limit(50)
        )
    ).scalars().all()
    return [_source_to_response(s) for s in sources]


@router.get("/{source_id}/markdown")
async def download_knowledge_markdown(
    source_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Download the extracted content as a Markdown (.md) file."""
    target_org_id = await _resolve_authorized_org_id(organization_id, current_user, session)
    source = (
        await session.execute(
            select(KnowledgeSource).where(
                KnowledgeSource.id == source_id,
                KnowledgeSource.organization_id == target_org_id,
            )
        )
    ).scalar_one_or_none()
    if not source:
        raise NotFoundException("Knowledge source not found")

    base_name = source.original_filename or source.title or "knowledge"
    import re
    safe_name = re.sub(r"[^\w\-.]", "-", base_name)
    filename = safe_name if safe_name.endswith(".md") else f"{safe_name}.md"

    return Response(
        content=source.extracted_content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/file", response_model=KnowledgeSourceResponse, status_code=status.HTTP_201_CREATED)
async def import_file(
    file: UploadFile = File(...),
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> KnowledgeSourceResponse:
    """Upload and extract knowledge from PDF, DOCX, TXT, or Markdown documents."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )

    content_checksum, extracted_text, original_filename, file_size = (
        await DocumentImportService.process_uploaded_file(
            organization_id=target_org_id,
            file=file,
        )
    )

    existing = await _find_duplicate(session, target_org_id, content_checksum)
    if existing:
        return _source_to_response(existing, duplicate=True)

    import os
    ext = os.path.splitext(original_filename)[1].lower()
    if ext == ".pdf":
        src_type = KnowledgeSourceType.PDF
    elif ext == ".docx":
        src_type = KnowledgeSourceType.DOCX
    else:
        src_type = KnowledgeSourceType.TEXT

    source = KnowledgeSource(
        organization_id=target_org_id,
        source_type=src_type,
        title=original_filename,
        original_filename=original_filename,
        mime_type=file.content_type,
        extracted_content=extracted_text,
        extraction_status=KnowledgeExtractionStatus.EXTRACTED,
        content_checksum=content_checksum,
        source_metadata={"file_size": file_size, "imported_by": str(current_user.id)},
    )
    session.add(source)
    await session.commit()
    await session.refresh(source)
    return _source_to_response(source)


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge_source(
    source_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(require_authenticated),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a knowledge source. Knowledge already in the playbook stays until the owner edits it."""
    target_org_id = await _resolve_authorized_org_id(
        organization_id, current_user, session,
        [OrganizationRole.OWNER, OrganizationRole.ADMIN, OrganizationRole.MANAGER],
    )
    source = (
        await session.execute(
            select(KnowledgeSource).where(
                KnowledgeSource.id == source_id,
                KnowledgeSource.organization_id == target_org_id,
            )
        )
    ).scalar_one_or_none()
    if not source:
        raise NotFoundException("Knowledge source not found")

    audit = AuditLog(
        actor=str(current_user.id),
        action="knowledge_source.deleted",
        entity="KnowledgeSource",
        entity_id=str(source_id),
        meta={
            "title": source.title,
            "source_type": source.source_type.value,
            "organization_id": str(target_org_id),
        },
    )
    session.add(audit)
    await session.delete(source)
    await session.commit()
