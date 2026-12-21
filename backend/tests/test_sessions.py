import pytest

from tests.org_helpers import PASSWORD, auth


async def _register(client, email="sess@example.com"):
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Sess", "organization_name": "Sess Co"},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _refresh(client, token):
    return await client.post("/api/v1/auth/refresh", json={"refresh_token": token})


@pytest.mark.asyncio
async def test_refresh_rotates_the_token_and_each_one_works_once(async_client):
    first = await _register(async_client)
    r = await _refresh(async_client, first["refresh_token"])
    assert r.status_code == 200
    second = r.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert (await async_client.get("/api/v1/auth/me", headers=auth(second["access_token"]))).status_code == 200

    # The second refresh token is good once.
    third = (await _refresh(async_client, second["refresh_token"])).json()
    assert third["refresh_token"] not in (first["refresh_token"], second["refresh_token"])


@pytest.mark.asyncio
async def test_reusing_an_exchanged_refresh_token_ends_the_whole_session(async_client):
    first = await _register(async_client, "reuse@example.com")
    second = (await _refresh(async_client, first["refresh_token"])).json()

    stolen = await _refresh(async_client, first["refresh_token"])  # replayed copy
    assert stolen.status_code == 401
    # The legitimate holder's newer token is revoked as well.
    assert (await _refresh(async_client, second["refresh_token"])).status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_the_refresh_token(async_client):
    tokens = await _register(async_client, "logout@example.com")
    r = await async_client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 204
    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 401
    # Garbage is ignored rather than an error.
    assert (await async_client.post("/api/v1/auth/logout", json={"refresh_token": "nope"})).status_code == 204


@pytest.mark.asyncio
async def test_logout_all_signs_out_every_device(async_client):
    phone = await _register(async_client, "all@example.com")
    laptop = (
        await async_client.post("/api/v1/auth/login", json={"email": "all@example.com", "password": PASSWORD})
    ).json()

    assert (await async_client.post("/api/v1/auth/logout-all", headers=auth(laptop["access_token"]))).status_code == 204
    for session in (phone, laptop):
        assert (await async_client.get("/api/v1/auth/me", headers=auth(session["access_token"]))).status_code == 401
        assert (await _refresh(async_client, session["refresh_token"])).status_code == 401


@pytest.mark.asyncio
async def test_password_change_ends_other_sessions_but_keeps_this_one(async_client):
    other = await _register(async_client, "pwsess@example.com")
    this = (
        await async_client.post("/api/v1/auth/login", json={"email": "pwsess@example.com", "password": PASSWORD})
    ).json()
    r = await async_client.post(
        "/api/v1/auth/change-password", headers=auth(this["access_token"]),
        json={"current_password": PASSWORD, "new_password": "another-long-password"},
    )
    assert r.status_code == 200
    fresh = r.json()
    assert (await async_client.get("/api/v1/auth/me", headers=auth(fresh["access_token"]))).status_code == 200
    assert (await _refresh(async_client, fresh["refresh_token"])).status_code == 200
    assert (await _refresh(async_client, other["refresh_token"])).status_code == 401


@pytest.mark.asyncio
async def test_access_token_cannot_be_used_as_refresh_token(async_client):
    tokens = await _register(async_client, "kind@example.com")
    assert (await _refresh(async_client, tokens["access_token"])).status_code == 401
