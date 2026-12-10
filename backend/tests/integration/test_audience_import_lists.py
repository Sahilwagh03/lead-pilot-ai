"""An imported list targets every lead the import touched, including updated existing leads."""

import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead import Lead, LeadStatus
from app.models.organization import Organization
from app.models.phase3 import ContactImport, ContactImportRow
from app.services.broadcasts.audience import audience_summary


@pytest.mark.asyncio
async def test_import_list_includes_created_and_updated_leads(db_session: AsyncSession):
    org = Organization(name="Audience Org", slug=f"aud-{uuid.uuid4().hex[:8]}")
    db_session.add(org)
    await db_session.flush()

    imp = ContactImport(organization_id=org.id, source_type="TEXT", file_kind="TXT", status="COMPLETED")
    other = ContactImport(organization_id=org.id, source_type="TEXT", file_kind="TXT", status="COMPLETED")
    db_session.add_all([imp, other])
    await db_session.flush()

    def lead(phone: str, import_id=None) -> Lead:
        return Lead(
            organization_id=org.id, whatsapp_phone=phone, current_status=LeadStatus.NEW, lead_score=0,
            consent_source="IMPORT_ATTESTED", import_id=import_id,
        )

    created = lead("+919800000001", import_id=imp.id)  # created by this import
    existing = lead("+919800000002")  # existed before, updated by this import
    unrelated = lead("+919800000003", import_id=other.id)
    db_session.add_all([created, existing, unrelated])
    await db_session.flush()

    db_session.add_all([
        ContactImportRow(import_id=imp.id, row_number=1, raw=[], status="IMPORTED", lead_id=created.id),
        ContactImportRow(import_id=imp.id, row_number=2, raw=[], status="IMPORTED", lead_id=existing.id),
    ])
    await db_session.flush()

    summary = await audience_summary(db_session, org.id, {"import_ids": [str(imp.id)]})
    assert summary["sendable"] == 2
