"""Unit tests for PlaybookRepository, PlaybookService validation, and version lifecycle."""

import uuid
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.business_playbook import PlaybookVersionStatus
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.playbook_repository import PlaybookRepository
from app.schemas.playbook import PlaybookDraftUpdate
from app.services.playbook.service import PlaybookService


@pytest.mark.asyncio
async def test_playbook_lifecycle_and_versioning(db_session: AsyncSession):
    # 1. Create Organization
    org_repo = OrganizationRepository(db_session)
    org = await org_repo.create_organization(name="Dental Care", slug="dental-care")
    await db_session.commit()

    # 2. Get or initialize Playbook
    pb_service = PlaybookService(db_session)
    pb = await pb_service.get_or_initialize_playbook(org.id)
    await db_session.commit()

    assert pb.id is not None
    assert pb.organization_id == org.id

    # 3. Update Draft
    update_payload = PlaybookDraftUpdate(
        company_profile={"business_name": "Dental Care Clinic", "industry": "Dentistry"},
        services_and_pricing=[
            {"name": "Teeth Cleaning", "starting_price": 1500, "currency": "INR"}
        ],
        additional_knowledge="We use painless laser technology.",
    )
    draft = await pb_service.save_draft(org.id, update_payload)
    assert draft.company_profile["business_name"] == "Dental Care Clinic"
    assert len(draft.services_and_pricing) == 1
    assert draft.status == PlaybookVersionStatus.DRAFT

    # 4. Validate
    val = pb_service.validate_version_data(draft)
    assert val.is_valid is True
    assert len(val.errors) == 0

    # 5. Publish Draft
    published = await pb_service.publish_playbook(org.id)
    assert published.status == PlaybookVersionStatus.PUBLISHED
    assert published.published_at is not None
    assert published.content_hash is not None

    # Check active version pointer
    active = await pb_service.get_active_playbook_version(org.id)
    assert active is not None
    assert active.id == published.id


@pytest.mark.asyncio
async def test_playbook_validation_errors(db_session: AsyncSession):
    pb_service = PlaybookService(db_session)
    org_repo = OrganizationRepository(db_session)
    org = await org_repo.create_organization(name="Test Org", slug="test-org")
    await db_session.commit()

    pb = await pb_service.get_or_initialize_playbook(org.id)
    draft = await pb_service.repo.get_draft_version(pb.id)
    assert draft is not None

    # Blank business name
    draft.company_profile = {"business_name": " "}
    draft.services_and_pricing = [{"name": "Web", "starting_price": -500}]
    draft.qualification_config = {"max_questions_per_message": 5, "target_fields": [{"name": "dup"}, {"name": "dup"}]}

    val = pb_service.validate_version_data(draft)
    assert val.is_valid is False
    assert any("business_name" in e for e in val.errors)
    assert any("negative" in e for e in val.errors)
    assert any("max_questions_per_message" in e for e in val.errors)
    assert any("Duplicate" in e for e in val.errors)
