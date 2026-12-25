import pytest


@pytest.mark.asyncio
async def test_register_creates_account_and_returns_tokens(async_client):
    response = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@example.com",
            "password": "correct-horse-battery-staple",
            "full_name": "Ada Owner",
            "organization_name": "Acme Corp",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert "access_token" in body
    # The refresh token is only in the HttpOnly cookie, never readable by page scripts.
    assert "refresh_token" not in body
    assert response.cookies.get("nexus_refresh")


@pytest.mark.asyncio
async def test_register_rejects_duplicate_email(async_client):
    payload = {
        "email": "dup@example.com",
        "password": "correct-horse-battery-staple",
        "full_name": "Ada Owner",
        "organization_name": "Acme Corp",
    }
    first = await async_client.post("/api/v1/auth/register", json=payload)
    assert first.status_code == 201

    second = await async_client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_login_with_correct_password_succeeds(async_client):
    await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "login@example.com",
            "password": "correct-horse-battery-staple",
            "full_name": "Ada Owner",
            "organization_name": "Acme Corp",
        },
    )
    response = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "login@example.com", "password": "correct-horse-battery-staple"},
    )
    assert response.status_code == 200
    assert "access_token" in response.json()


@pytest.mark.asyncio
async def test_login_with_wrong_password_is_rejected(async_client):
    await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "wrongpw@example.com",
            "password": "correct-horse-battery-staple",
            "full_name": "Ada Owner",
            "organization_name": "Acme Corp",
        },
    )
    response = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "wrongpw@example.com", "password": "not-the-right-password"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_requires_a_valid_bearer_token(async_client):
    unauthenticated = await async_client.get("/api/v1/auth/me")
    assert unauthenticated.status_code == 401

    register_response = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "me@example.com",
            "password": "correct-horse-battery-staple",
            "full_name": "Ada Owner",
            "organization_name": "Acme Corp",
        },
    )
    access_token = register_response.json()["access_token"]

    authenticated = await async_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert authenticated.status_code == 200
    body = authenticated.json()
    assert body["email"] == "me@example.com"
    assert body["memberships"][0]["role"] == "owner"
    assert body["memberships"][0]["organization_name"] == "Acme Corp"


@pytest.mark.asyncio
async def test_health_endpoint_reports_database_not_configured_without_override(async_client, monkeypatch):
    # The /health endpoint doesn't use get_db, so the dependency override in
    # async_client doesn't affect it. backend/.env now holds a real Neon
    # connection string for local development, so this test explicitly
    # forces the unconfigured case rather than relying on the ambient
    # environment to lack one.
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "database_url", "")
    response = await async_client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["database_configured"] is False
