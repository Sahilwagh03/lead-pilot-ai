"""Integration tests for encrypted per-organization API key configuration (BYOK)."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.organization_secret import OrganizationSecret
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository
from app.services.ai.client import GeminiAIClient


@pytest.mark.asyncio
async def test_org_api_keys_lifecycle_and_encryption(
    client: AsyncClient,
    db_session: AsyncSession,
    test_admin_user: User,
):
    from app.models.organization import Organization, OrganizationRole, OrganizationUser

    org = Organization(name="BYOK Test Org", slug="byok-test-org")
    db_session.add(org)
    await db_session.flush()
    db_session.add(
        OrganizationUser(
            organization_id=org.id,
            user_id=test_admin_user.id,
            role=OrganizationRole.OWNER,
        )
    )
    await db_session.commit()

    token = create_access_token(
        subject=str(test_admin_user.id),
        email=test_admin_user.email,
        role=test_admin_user.role.value,
    )
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Initial list shows platform default for gemini
    list_res = await client.get(f"/api/v1/settings/api-keys?organization_id={org.id}", headers=headers)
    assert list_res.status_code == 200
    items = {item["provider"]: item for item in list_res.json()}
    assert items["gemini"]["configured"] is False
    assert items["gemini"]["using_platform_default"] is True

    # 2. Save custom Gemini key
    raw_key = "AIzaSyTestSecretKey_7890"
    put_res = await client.put(
        f"/api/v1/settings/api-keys/gemini?organization_id={org.id}",
        json={"api_key": raw_key, "metadata": {"model_name": "gemini-2.5-flash"}},
        headers=headers,
    )
    assert put_res.status_code == 200
    saved = put_res.json()
    assert saved["configured"] is True
    assert saved["key_hint"] == "••••7890"
    assert raw_key not in str(saved)

    # 3. Stored DB row is encrypted (does not contain plaintext)
    row = (
        await db_session.execute(
            select(OrganizationSecret).where(
                OrganizationSecret.organization_id == org.id,
                OrganizationSecret.provider == "gemini",
            )
        )
    ).scalar_one()
    assert raw_key not in row.encrypted_api_key

    # 4. GeminiAIClient.for_organization resolves the decrypted org key & model
    resolved_client = await GeminiAIClient.for_organization(org.id, db_session)
    assert resolved_client.api_key == raw_key
    assert resolved_client.model_name == "gemini-2.5-flash"

    # 5. Test mock key endpoint
    test_res = await client.post(
        f"/api/v1/settings/api-keys/gemini/test?organization_id={org.id}",
        json={"api_key": "mock_gemini_api_key"},
        headers=headers,
    )
    assert test_res.status_code == 200
    assert test_res.json()["valid"] is True

    # 6. Delete key -> reverts to platform default
    del_res = await client.delete(f"/api/v1/settings/api-keys/gemini?organization_id={org.id}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["configured"] is False
    assert del_res.json()["using_platform_default"] is True


@pytest.mark.asyncio
async def test_multi_provider_default_selection_and_fallback(
    client: AsyncClient,
    db_session: AsyncSession,
    test_admin_user: User,
    monkeypatch,
):
    from types import SimpleNamespace
    from app.models.organization import Organization, OrganizationRole, OrganizationUser
    from app.services.ai.factory import AIProviderFactory, FallbackAIProvider

    org = Organization(name="Multi AI Org", slug="multi-ai-org")
    db_session.add(org)
    await db_session.flush()
    db_session.add(
        OrganizationUser(
            organization_id=org.id,
            user_id=test_admin_user.id,
            role=OrganizationRole.OWNER,
        )
    )
    await db_session.commit()

    token = create_access_token(
        subject=str(test_admin_user.id),
        email=test_admin_user.email,
        role=test_admin_user.role.value,
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Save Gemini and Anthropic (marking Anthropic as default)
    await client.put(
        f"/api/v1/settings/api-keys/gemini?organization_id={org.id}",
        json={"api_key": "mock_gemini_api_key", "metadata": {"is_default_ai": True}},
        headers=headers,
    )
    put_ant = await client.put(
        f"/api/v1/settings/api-keys/anthropic?organization_id={org.id}",
        json={
            "api_key": "mock_ant_key_1234",
            "metadata": {"model_name": "claude-sonnet-4-5-20250929", "is_default_ai": True},
        },
        headers=headers,
    )
    assert put_ant.status_code == 200

    # Verify Gemini's is_default_ai was cleared
    items = {i["provider"]: i for i in (await client.get(f"/api/v1/settings/api-keys?organization_id={org.id}", headers=headers)).json()}
    assert items["anthropic"]["metadata"]["is_default_ai"] is True
    assert items["gemini"]["metadata"]["is_default_ai"] is False

    # Factory returns FallbackAIProvider (primary=anthropic, fallback=gemini)
    prov = await AIProviderFactory.for_organization(org.id, db_session)
    assert isinstance(prov, FallbackAIProvider)
    assert prov.primary.provider_name == "anthropic"
    assert prov.fallback is not None
    assert prov.fallback.provider_name == "gemini"

    # Test mock Anthropic key via /test endpoint
    test_res = await client.post(
        f"/api/v1/settings/api-keys/anthropic/test?organization_id={org.id}",
        json={},
        headers=headers,
    )
    assert test_res.status_code == 200
    assert test_res.json()["valid"] is True
