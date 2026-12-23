import re

import pytest

from app.api.v1.auth import _get_email_sender_dependency
from app.email.sender import DisabledSender, LogSender, get_email_sender
from app.main import app
from tests.org_helpers import PASSWORD, auth, register


class Outbox:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)
        return True

    def token(self):
        return re.search(r"token=([\w-]+)", self.messages[-1].text).group(1)


@pytest.fixture()
def outbox():
    box = Outbox()
    app.dependency_overrides[_get_email_sender_dependency] = lambda: box
    yield box
    app.dependency_overrides.pop(_get_email_sender_dependency, None)


async def _forgot(client, email):
    return await client.post("/api/v1/auth/forgot-password", json={"email": email})


async def _reset(client, token, password="a-fresh-new-password"):
    return await client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": password})


async def _login(client, email, password):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


@pytest.mark.asyncio
async def test_reset_flow_sets_the_new_password_and_signs_out_everywhere(async_client, outbox):
    token, org = await register(async_client, "reset@example.com")
    r = await _forgot(async_client, "reset@example.com")
    assert r.status_code == 202
    [message] = outbox.messages
    assert message.to == "reset@example.com"
    assert "/reset-password?token=" in message.text and "/reset-password?token=" in message.html

    link = outbox.token()
    assert (await async_client.post("/api/v1/auth/reset-password/check", json={"token": link})).status_code == 204
    assert (await _reset(async_client, link)).status_code == 204

    assert (await _login(async_client, "reset@example.com", PASSWORD)).status_code == 401
    assert (await _login(async_client, "reset@example.com", "a-fresh-new-password")).status_code == 200
    # The session that existed before the reset no longer works.
    assert (await async_client.get("/api/v1/auth/me", headers=auth(token))).status_code == 401


@pytest.mark.asyncio
async def test_a_link_works_once(async_client, outbox):
    await register(async_client, "once@example.com")
    await _forgot(async_client, "once@example.com")
    link = outbox.token()
    assert (await _reset(async_client, link)).status_code == 204
    again = await _reset(async_client, link, "yet-another-password")
    assert again.status_code == 400
    assert "invalid or has expired" in again.json()["detail"]


@pytest.mark.asyncio
async def test_only_the_newest_link_works(async_client, outbox):
    await register(async_client, "newest@example.com")
    await _forgot(async_client, "newest@example.com")
    first = outbox.token()
    await _forgot(async_client, "newest@example.com")
    second = outbox.token()
    assert (await _reset(async_client, first)).status_code == 400
    assert (await _reset(async_client, second)).status_code == 204


@pytest.mark.asyncio
async def test_unknown_email_gets_the_same_answer_and_no_email(async_client, outbox):
    r = await _forgot(async_client, "nobody-here@example.com")
    assert r.status_code == 202
    assert outbox.messages == []


@pytest.mark.asyncio
async def test_expired_link_is_rejected(async_client, outbox, monkeypatch):
    await register(async_client, "expired@example.com")
    monkeypatch.setattr("app.services.password_reset_service.get_settings", lambda: _Expired())
    await _forgot(async_client, "expired@example.com")
    assert (await _reset(async_client, outbox.token())).status_code == 400


class _Expired:
    password_reset_expire_minutes = -1
    frontend_base_url = "http://localhost:3000"


@pytest.mark.asyncio
async def test_garbage_token_and_weak_password_are_rejected(async_client):
    assert (await _reset(async_client, "x" * 20)).status_code == 400
    assert (await _reset(async_client, "x" * 20, "short")).status_code == 422


def test_email_sender_choice(monkeypatch):
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "app_env", "development")
    assert isinstance(get_email_sender(), LogSender)
    monkeypatch.setattr(settings, "app_env", "production")
    assert isinstance(get_email_sender(), DisabledSender)
