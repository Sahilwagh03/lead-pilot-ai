"""Integration tests for Organization and WhatsApp channel REST APIs."""

import uuid
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.organization import OrganizationRole
from app.models.user import User, UserRole
from app.repositories.organization_repository import OrganizationRepository


@pytest.fixture
def auth_headers_agent(test_agent_user: User):
    token = create_access_token(
        subject=str(test_agent_user.id),
        email=test_agent_user.email,
        role=test_agent_user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_admin(test_admin_user: User):
    token = create_access_token(
        subject=str(test_admin_user.id),
        email=test_admin_user.email,
        role=test_admin_user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_create_and_get_organization(
    client: AsyncClient,
    test_agent_user: User,
    auth_headers_agent: dict[str, str],
):
    payload = {
        "name": "Urban Dental Studio",
        "slug": "urban-dental",
        "industry": "Dental Healthcare",
        "description": "Multi-speciality dental clinic in Mumbai",
        "website": "https://urbandental.example.com",
    }

    # 1. Create Organization
    res = await client.post("/api/v1/organizations", json=payload, headers=auth_headers_agent)
    assert res.status_code == 201
    data = res.json()
    org_id = data["id"]
    assert data["name"] == "Urban Dental Studio"
    assert data["slug"] == "urban-dental"

    # 2. Get Organization details
    res_get = await client.get(f"/api/v1/organizations/{org_id}", headers=auth_headers_agent)
    assert res_get.status_code == 200
    assert res_get.json()["id"] == org_id

    # 3. List Organizations
    res_list = await client.get("/api/v1/organizations", headers=auth_headers_agent)
    assert res_list.status_code == 200
    org_ids = [o["id"] for o in res_list.json()]
    assert org_id in org_ids


@pytest.mark.asyncio
async def test_tenant_isolation_forbidden_access(
    client: AsyncClient,
    db_session: AsyncSession,
    test_agent_user: User,
    auth_headers_agent: dict[str, str],
):
    # Create an organization belonging to a different user
    repo = OrganizationRepository(db_session)
    other_org = await repo.create_organization(name="Other Client Org", slug="other-client")
    other_user_id = uuid.uuid4()
    await repo.add_user_to_org(other_org.id, other_user_id, OrganizationRole.OWNER)
    await db_session.commit()

    # Current agent user tries to access other_org without membership -> 403 Forbidden
    res = await client.get(f"/api/v1/organizations/{other_org.id}", headers=auth_headers_agent)
    assert res.status_code == 403
    data = res.json()
    error_msg = data.get("error", {}).get("message") or data.get("detail", "")
    assert "not a member" in error_msg.lower()


@pytest.mark.asyncio
async def test_channel_registration_and_listing(
    client: AsyncClient,
    test_agent_user: User,
    auth_headers_agent: dict[str, str],
):
    # 1. Create org
    res_org = await client.post(
        "/api/v1/organizations",
        json={"name": "Zenith Real Estate", "slug": "zenith-realestate"},
        headers=auth_headers_agent,
    )
    org_id = res_org.json()["id"]

    # 2. Register WhatsApp channel
    channel_payload = {
        "phone_number_id": "1122334455667788",
        "waba_id": "99887766554433",
        "display_phone_number": "+1 555-432-1098",
        "provider": "META_CLOUD",
    }
    res_chan = await client.post(
        f"/api/v1/organizations/{org_id}/channels",
        json=channel_payload,
        headers=auth_headers_agent,
    )
    assert res_chan.status_code == 201
    assert res_chan.json()["phone_number_id"] == "1122334455667788"

    # 3. List channels
    res_list = await client.get(f"/api/v1/organizations/{org_id}/channels", headers=auth_headers_agent)
    assert res_list.status_code == 200
    assert len(res_list.json()) == 1
    assert res_list.json()[0]["display_phone_number"] == "+1 555-432-1098"
