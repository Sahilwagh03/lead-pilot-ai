"""Integration tests for Playbook REST APIs."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.organization import OrganizationRole
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository


@pytest.fixture
def auth_headers_agent(test_agent_user: User):
    token = create_access_token(
        subject=str(test_agent_user.id),
        email=test_agent_user.email,
        role=test_agent_user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_playbook_full_api_flow(
    client: AsyncClient,
    db_session: AsyncSession,
    test_agent_user: User,
    auth_headers_agent: dict[str, str],
):
    # 1. Create Organization for user
    org_repo = OrganizationRepository(db_session)
    org = await org_repo.create_organization(name="Elite Real Estate", slug="elite-realty")
    await org_repo.add_user_to_org(org.id, test_agent_user.id, OrganizationRole.OWNER)
    await db_session.commit()

    # 2. GET /api/v1/playbook
    res_get = await client.get(f"/api/v1/playbook?organization_id={org.id}", headers=auth_headers_agent)
    assert res_get.status_code == 200
    data = res_get.json()
    assert data["organization_id"] == str(org.id)
    assert data["draft_version"] is not None

    # 3. PUT /api/v1/playbook/draft
    draft_payload = {
        "company_profile": {
            "business_name": "Elite Real Estate Brokers",
            "industry": "Real Estate",
            "operating_hours": "Mon-Sun 9:00 AM - 8:00 PM",
        },
        "services_and_pricing": [
            {
                "name": "Luxury Apartment Sales",
                "description": "3BHK and 4BHK apartments in South Mumbai",
                "starting_price": 50000000,
                "currency": "INR",
            }
        ],
        "qualification_config": {
            "target_fields": [
                {"name": "property_type", "type": "TEXT", "required": True},
                {"name": "budget", "type": "CURRENCY", "required": True},
            ],
            "max_questions_per_message": 1,
        },
        "additional_knowledge": "Site visits are available on Saturdays and Sundays.",
    }
    res_put = await client.put(
        f"/api/v1/playbook/draft?organization_id={org.id}",
        json=draft_payload,
        headers=auth_headers_agent,
    )
    assert res_put.status_code == 200
    assert res_put.json()["company_profile"]["business_name"] == "Elite Real Estate Brokers"

    # 4. POST /api/v1/playbook/validate
    res_val = await client.post(
        f"/api/v1/playbook/validate?organization_id={org.id}",
        headers=auth_headers_agent,
    )
    assert res_val.status_code == 200
    assert res_val.json()["is_valid"] is True

    # 5. POST /api/v1/playbook/publish
    res_pub = await client.post(
        f"/api/v1/playbook/publish?organization_id={org.id}",
        headers=auth_headers_agent,
    )
    assert res_pub.status_code == 200
    pub_data = res_pub.json()
    assert pub_data["status"] == "PUBLISHED"
    v1_id = pub_data["id"]

    # 6. GET /api/v1/playbook/versions
    res_vers = await client.get(
        f"/api/v1/playbook/versions?organization_id={org.id}",
        headers=auth_headers_agent,
    )
    assert res_vers.status_code == 200
    assert len(res_vers.json()) >= 1

    # 7. Rollback to v1
    res_rb = await client.post(
        f"/api/v1/playbook/rollback/{v1_id}?organization_id={org.id}",
        headers=auth_headers_agent,
    )
    assert res_rb.status_code == 200
    assert res_rb.json()["id"] == v1_id
    assert res_rb.json()["status"] == "PUBLISHED"
