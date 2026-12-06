"""Integration tests for AI Agent Preview / Test-Chat REST API."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.organization import OrganizationRole
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository
from app.services.playbook.service import PlaybookService


@pytest.fixture
def auth_headers_agent(test_agent_user: User):
    token = create_access_token(
        subject=str(test_agent_user.id),
        email=test_agent_user.email,
        role=test_agent_user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_preview_chat_isolated_execution(
    client: AsyncClient,
    db_session: AsyncSession,
    test_agent_user: User,
    auth_headers_agent: dict[str, str],
):
    # 1. Create org and publish a playbook
    org_repo = OrganizationRepository(db_session)
    org = await org_repo.create_organization(name="FitZone Gym", slug="fitzone-gym")
    await org_repo.add_user_to_org(org.id, test_agent_user.id, OrganizationRole.OWNER)

    pb_service = PlaybookService(db_session)
    pb = await pb_service.get_or_initialize_playbook(org.id)
    draft = await pb_service.repo.get_draft_version(pb.id)
    draft.company_profile = {
        "business_name": "FitZone Gym Mumbai",
        "industry": "Fitness",
        "description": "24/7 fitness center with personal trainers and steam room.",
    }
    draft.services_and_pricing = [
        {"name": "Annual Membership", "starting_price": 18000, "currency": "INR"}
    ]
    await pb_service.publish_playbook(org.id)
    await db_session.commit()

    # 2. Invoke /api/v1/agents/test-chat
    chat_payload = {
        "message": "Hi, what are your membership fees for a year?",
        "use_draft": False,
        "history": [],
    }

    res = await client.post(
        f"/api/v1/agents/test-chat?organization_id={org.id}",
        json=chat_payload,
        headers=auth_headers_agent,
    )

    assert res.status_code == 200
    data = res.json()
    assert data["reply"] is not None
    assert "FitZone Gym Mumbai" in data["system_instruction_preview"]
    assert data["confidence"] >= 0.0
