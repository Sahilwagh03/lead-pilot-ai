"""Unit tests for multi-tenant Organization, OrganizationUser, and WhatsAppChannel models/repositories."""

import uuid
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import ChannelProvider, OrganizationRole, OrganizationStatus
from app.repositories.organization_repository import OrganizationRepository


@pytest.mark.asyncio
async def test_create_organization_and_retrieve(db_session: AsyncSession):
    repo = OrganizationRepository(db_session)
    org = await repo.create_organization(
        name="Apollo Healthcare",
        slug="apollo-healthcare",
        industry="Medical",
        description="Private Hospital & Clinics",
        website="https://apollo.example.com",
    )
    await db_session.commit()

    assert org.id is not None
    assert org.slug == "apollo-healthcare"
    assert org.status == OrganizationStatus.ACTIVE

    fetched = await repo.get_by_id(org.id)
    assert fetched is not None
    assert fetched.name == "Apollo Healthcare"

    by_slug = await repo.get_by_slug("apollo-healthcare")
    assert by_slug is not None
    assert by_slug.id == org.id


@pytest.mark.asyncio
async def test_organization_user_roles(db_session: AsyncSession):
    repo = OrganizationRepository(db_session)
    org = await repo.create_organization(name="Apex Realty", slug="apex-realty")
    user_id = uuid.uuid4()

    link = await repo.add_user_to_org(
        organization_id=org.id,
        user_id=user_id,
        role=OrganizationRole.OWNER,
    )
    await db_session.commit()

    assert link.role == OrganizationRole.OWNER

    role = await repo.get_user_role(org.id, user_id)
    assert role == OrganizationRole.OWNER

    # Non-member check
    random_user = uuid.uuid4()
    non_role = await repo.get_user_role(org.id, random_user)
    assert non_role is None


@pytest.mark.asyncio
async def test_whatsapp_channel_binding_and_lookup(db_session: AsyncSession):
    repo = OrganizationRepository(db_session)
    org = await repo.create_organization(name="FitPulse Gym", slug="fitpulse-gym")

    phone_id = "987654321098765"
    channel = await repo.create_channel(
        organization_id=org.id,
        phone_number_id=phone_id,
        provider=ChannelProvider.META_CLOUD,
        waba_id="11223344556677",
        display_phone_number="+1 555-019-2834",
    )
    await db_session.commit()

    assert channel.id is not None
    assert channel.phone_number_id == phone_id
    assert channel.provider == ChannelProvider.META_CLOUD

    # Look up by Meta phone_number_id for incoming webhook routing
    found_channel = await repo.get_channel_by_phone_number_id(phone_id)
    assert found_channel is not None
    assert found_channel.organization_id == org.id
    assert found_channel.organization.name == "FitPulse Gym"
