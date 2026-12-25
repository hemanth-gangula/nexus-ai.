"""Sessions: the refresh token lives in an HttpOnly cookie, rotates on use
and is revoked on sign-out."""

import pytest

from app.security.refresh_cookie import COOKIE_NAME, COOKIE_PATH
from tests.org_helpers import PASSWORD, auth


def _session(response):
    """Access token from the body, refresh token from the Set-Cookie."""
    assert response.status_code in (200, 201), response.text
    assert "refresh_token" not in response.json()
    return {"access_token": response.json()["access_token"], "refresh_token": response.cookies[COOKIE_NAME]}


async def _register(client, email="sess@example.com"):
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Sess", "organization_name": "Sess Co"},
    )
    client.cookies.clear()  # each test drives cookies explicitly, like separate browsers
    return _session(r)


async def _with_cookie(client, path, token, **kwargs):
    client.cookies.clear()
    headers = {**kwargs.pop("headers", {}), "Cookie": f"{COOKIE_NAME}={token}"}
    r = await client.post(path, headers=headers, **kwargs)
    return r


async def _refresh(client, token):
    return await _with_cookie(client, "/api/v1/auth/refresh", token)


@pytest.fixture
def no_grace(monkeypatch):
    monkeypatch.setattr("app.services.token_service.REUSE_GRACE_SECONDS", -1)


@pytest.mark.asyncio
async def test_sign_in_sets_an_httponly_cookie_scoped_to_auth(async_client):
    r = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "cookie@example.com", "password": PASSWORD, "full_name": "C", "organization_name": "C"},
    )
    header = r.headers["set-cookie"]
    assert header.startswith(f"{COOKIE_NAME}=")
    assert "HttpOnly" in header
    assert f"Path={COOKIE_PATH}" in header
    assert "SameSite=lax" in header
    assert "Max-Age=604800" in header  # 7 days
    assert "Secure" not in header  # development: plain http://localhost
    assert "refresh_token" not in r.json()


@pytest.mark.asyncio
async def test_refresh_rotates_the_cookie_and_each_one_works_once(async_client, no_grace):
    first = await _register(async_client)
    second = _session(await _refresh(async_client, first["refresh_token"]))
    assert second["refresh_token"] != first["refresh_token"]
    assert (await async_client.get("/api/v1/auth/me", headers=auth(second["access_token"]))).status_code == 200
    third = _session(await _refresh(async_client, second["refresh_token"]))
    assert third["refresh_token"] not in (first["refresh_token"], second["refresh_token"])


@pytest.mark.asyncio
async def test_refresh_without_a_cookie_is_401(async_client):
    async_client.cookies.clear()
    r = await async_client.post("/api/v1/auth/refresh")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_reusing_an_exchanged_refresh_token_ends_the_whole_session(async_client, no_grace):
    first = await _register(async_client, "reuse@example.com")
    second = _session(await _refresh(async_client, first["refresh_token"]))

    stolen = await _refresh(async_client, first["refresh_token"])  # replayed copy
    assert stolen.status_code == 401
    # A rejected refresh also removes the cookie.
    assert f'{COOKIE_NAME}=""' in stolen.headers["set-cookie"] and "Max-Age=0" in stolen.headers["set-cookie"]
    # The legitimate holder's newer token is revoked as well.
    assert (await _refresh(async_client, second["refresh_token"])).status_code == 401


@pytest.mark.asyncio
async def test_two_tabs_refreshing_at_once_both_stay_signed_in(async_client):
    first = await _register(async_client, "tabs@example.com")
    tab_a = _session(await _refresh(async_client, first["refresh_token"]))
    # Tab B sends the same cookie a moment later: within the grace window it still works.
    tab_b = _session(await _refresh(async_client, first["refresh_token"]))
    assert tab_a["refresh_token"] != tab_b["refresh_token"]
    for tab in (tab_a, tab_b):
        assert (await _refresh(async_client, tab["refresh_token"])).status_code == 200


@pytest.mark.asyncio
async def test_a_signed_out_token_is_not_revived_by_the_grace_window(async_client):
    first = await _register(async_client, "graceout@example.com")
    second = _session(await _refresh(async_client, first["refresh_token"]))
    assert (await _with_cookie(async_client, "/api/v1/auth/logout", second["refresh_token"])).status_code == 204
    # The first token was exchanged seconds ago, but the session has ended.
    assert (await _refresh(async_client, first["refresh_token"])).status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_the_token_and_clears_the_cookie(async_client):
    tokens = await _register(async_client, "logout@example.com")
    r = await _with_cookie(async_client, "/api/v1/auth/logout", tokens["refresh_token"])
    assert r.status_code == 204
    assert "Max-Age=0" in r.headers["set-cookie"]
    assert (await _refresh(async_client, tokens["refresh_token"])).status_code == 401
    # Garbage, or no cookie at all, is ignored rather than an error.
    assert (await _with_cookie(async_client, "/api/v1/auth/logout", "nope")).status_code == 204
    async_client.cookies.clear()
    assert (await async_client.post("/api/v1/auth/logout")).status_code == 204


@pytest.mark.asyncio
async def test_other_sites_cannot_use_the_cookie(async_client):
    tokens = await _register(async_client, "origin@example.com")
    evil = {"Origin": "https://evil.example"}
    r = await _with_cookie(async_client, "/api/v1/auth/refresh", tokens["refresh_token"], headers=evil)
    assert r.status_code == 403
    assert (await _with_cookie(async_client, "/api/v1/auth/logout", tokens["refresh_token"], headers=evil)).status_code == 403
    # Our own frontend is fine.
    ours = {"Origin": "http://localhost:3000"}
    assert (await _with_cookie(async_client, "/api/v1/auth/refresh", tokens["refresh_token"], headers=ours)).status_code == 200


@pytest.mark.asyncio
async def test_a_token_from_before_the_cookie_moves_over_to_it(async_client):
    tokens = await _register(async_client, "legacy@example.com")
    async_client.cookies.clear()
    r = await async_client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    moved = _session(r)
    assert (await _refresh(async_client, moved["refresh_token"])).status_code == 200


@pytest.mark.asyncio
async def test_logout_all_signs_out_every_device(async_client):
    phone = await _register(async_client, "all@example.com")
    laptop = _session(
        await async_client.post("/api/v1/auth/login", json={"email": "all@example.com", "password": PASSWORD})
    )
    r = await async_client.post("/api/v1/auth/logout-all", headers=auth(laptop["access_token"]))
    assert r.status_code == 204 and "Max-Age=0" in r.headers["set-cookie"]
    for session in (phone, laptop):
        assert (await async_client.get("/api/v1/auth/me", headers=auth(session["access_token"]))).status_code == 401
        assert (await _refresh(async_client, session["refresh_token"])).status_code == 401


@pytest.mark.asyncio
async def test_password_change_ends_other_sessions_but_keeps_this_one(async_client):
    other = await _register(async_client, "pwsess@example.com")
    this = _session(
        await async_client.post("/api/v1/auth/login", json={"email": "pwsess@example.com", "password": PASSWORD})
    )
    r = await async_client.post(
        "/api/v1/auth/change-password", headers=auth(this["access_token"]),
        json={"current_password": PASSWORD, "new_password": "another-long-password"},
    )
    fresh = _session(r)
    assert (await async_client.get("/api/v1/auth/me", headers=auth(fresh["access_token"]))).status_code == 200
    assert (await _refresh(async_client, fresh["refresh_token"])).status_code == 200
    assert (await _refresh(async_client, other["refresh_token"])).status_code == 401


@pytest.mark.asyncio
async def test_access_token_cannot_be_used_as_refresh_token(async_client):
    tokens = await _register(async_client, "kind@example.com")
    assert (await _refresh(async_client, tokens["access_token"])).status_code == 401
