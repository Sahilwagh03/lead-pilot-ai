"""Integration tests for Health and Auth API endpoints."""

import pytest
from httpx import AsyncClient

from app.models.user import User


@pytest.mark.asyncio
async def test_health_check_endpoint(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "timestamp" in data
    assert "environment" in data


@pytest.mark.asyncio
async def test_login_success_and_me(client: AsyncClient, test_admin_user: User):
    # 1. Login
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@leadpilot.com", "password": "admin_password_123"},
    )
    assert login_res.status_code == 200
    tokens = login_res.json()
    assert "access_token" in tokens
    assert "refresh_token" in tokens
    assert tokens["token_type"] == "bearer"

    # 2. Get profile with access token
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    user_data = me_res.json()
    assert user_data["email"] == "admin@leadpilot.com"
    assert user_data["role"] == "ADMIN"


@pytest.mark.asyncio
async def test_login_invalid_password_returns_401(client: AsyncClient, test_admin_user: User):
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@leadpilot.com", "password": "wrong_password"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.asyncio
async def test_refresh_token_rotation(client: AsyncClient, test_admin_user: User):
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@leadpilot.com", "password": "admin_password_123"},
    )
    refresh_token = login_res.json()["refresh_token"]

    # Rotate refresh token
    refresh_res = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert refresh_res.status_code == 200
    new_tokens = refresh_res.json()
    assert "access_token" in new_tokens
    assert "refresh_token" in new_tokens
    assert new_tokens["refresh_token"] != refresh_token

    # Re-using the old refresh token should now fail (revocation)
    old_res = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert old_res.status_code == 401
