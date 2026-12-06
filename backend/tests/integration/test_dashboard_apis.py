"""Integration tests for Leads, Tags, Knowledge, Dashboard, and Settings APIs."""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.lead import Lead, LeadStatus, LeadTemperature
from app.models.tag import Tag, TagCategory
from app.models.user import User


@pytest.fixture
async def auth_headers(test_admin_user: User):
    token = create_access_token(
        subject=str(test_admin_user.id),
        email=test_admin_user.email,
        role=test_admin_user.role.value,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_leads_crud_and_tags(client: AsyncClient, auth_headers, db_session: AsyncSession):
    # 1. Create a lead
    lead = Lead(
        whatsapp_phone="919876500000",
        name="Vikram Singh",
        current_status=LeadStatus.NEW,
        temperature=LeadTemperature.WARM,
    )
    db_session.add(lead)

    # Create a tag
    tag = Tag(name="SEO Service", category=TagCategory.SERVICE, color="#10B981")
    db_session.add(tag)
    await db_session.commit()
    await db_session.refresh(lead)
    await db_session.refresh(tag)

    # 2. List leads
    list_res = await client.get("/api/v1/leads?search=Vikram", headers=auth_headers)
    assert list_res.status_code == 200
    leads_data = list_res.json()
    assert len(leads_data) == 1
    assert leads_data[0]["name"] == "Vikram Singh"

    # 3. Assign tag to lead
    assign_tag_res = await client.post(
        f"/api/v1/leads/{lead.id}/tags",
        json={"tag_id": str(tag.id)},
        headers=auth_headers,
    )
    assert assign_tag_res.status_code == 201

    # 4. Get lead tags
    get_tags_res = await client.get(f"/api/v1/leads/{lead.id}/tags", headers=auth_headers)
    assert get_tags_res.status_code == 200
    tags_assigned = get_tags_res.json()
    assert len(tags_assigned) == 1
    assert tags_assigned[0]["name"] == "SEO Service"

    # 5. Patch lead status
    patch_res = await client.patch(
        f"/api/v1/leads/{lead.id}",
        json={"current_status": "QUALIFYING"},
        headers=auth_headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["current_status"] == "QUALIFYING"

    # 6. Timeline
    timeline_res = await client.get(f"/api/v1/leads/{lead.id}/timeline", headers=auth_headers)
    assert timeline_res.status_code == 200
    events = timeline_res.json()
    assert len(events) >= 1
    assert "QUALIFYING" in events[0]["title"]


@pytest.mark.asyncio
async def test_tags_api_crud(client: AsyncClient, auth_headers):
    # Create tag
    create_res = await client.post(
        "/api/v1/tags",
        json={
            "name": "Social Media Marketing",
            "category": "SERVICE",
            "color": "#EF4444",
        },
        headers=auth_headers,
    )
    assert create_res.status_code == 201
    tag_id = create_res.json()["id"]

    # List tags
    list_res = await client.get("/api/v1/tags", headers=auth_headers)
    assert list_res.status_code == 200
    assert any(t["name"] == "Social Media Marketing" for t in list_res.json())

    # Delete tag
    del_res = await client.delete(f"/api/v1/tags/{tag_id}", headers=auth_headers)
    assert del_res.status_code == 200


@pytest.mark.asyncio
async def test_knowledge_base_crud(client: AsyncClient, auth_headers):
    create_res = await client.post(
        "/api/v1/knowledge",
        json={
            "category": "PRICING",
            "title": "SEO Starter Retainer",
            "content": "Our SEO starter plan begins at ₹25,000 per month.",
            "question": "How much does SEO cost?",
            "answer": "Our packages start from ₹25,000 per month.",
            "language": "en",
        },
        headers=auth_headers,
    )
    assert create_res.status_code == 201
    _know_id = create_res.json()["id"]

    # List
    list_res = await client.get("/api/v1/knowledge?category=PRICING", headers=auth_headers)
    assert list_res.status_code == 200
    assert len(list_res.json()) >= 1


@pytest.mark.asyncio
async def test_dashboard_analytics_endpoints(client: AsyncClient, auth_headers):
    overview_res = await client.get("/api/v1/dashboard/overview", headers=auth_headers)
    assert overview_res.status_code == 200
    data = overview_res.json()
    assert "total_leads" in data
    assert "conversion_rate" in data

    status_res = await client.get("/api/v1/dashboard/lead-status", headers=auth_headers)
    assert status_res.status_code == 200

    temp_res = await client.get("/api/v1/dashboard/lead-temperature", headers=auth_headers)
    assert temp_res.status_code == 200

    conv_res = await client.get("/api/v1/dashboard/conversions", headers=auth_headers)
    assert conv_res.status_code == 200

    ai_usage_res = await client.get("/api/v1/dashboard/ai-usage", headers=auth_headers)
    assert ai_usage_res.status_code == 200


@pytest.mark.asyncio
async def test_settings_api(client: AsyncClient, auth_headers):
    get_res = await client.get("/api/v1/settings", headers=auth_headers)
    assert get_res.status_code == 200
    assert "ai_enabled" in get_res.json()

    patch_res = await client.patch(
        "/api/v1/settings",
        json={"ai_enabled": False, "default_language": "hi"},
        headers=auth_headers,
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["ai_enabled"] is False
    assert updated["default_language"] == "hi"
