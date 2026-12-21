import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import app


def test_every_response_has_a_request_id_and_security_headers(client):
    r = client.get("/api/v1/health")
    assert len(r.headers["x-request-id"]) == 32
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "strict-transport-security" not in r.headers  # HSTS only in production


def test_a_safe_incoming_request_id_is_kept_and_an_unsafe_one_replaced(client):
    assert client.get("/api/v1/health", headers={"X-Request-ID": "lb-abc12345"}).headers["x-request-id"] == "lb-abc12345"
    replaced = client.get("/api/v1/health", headers={"X-Request-ID": "<script>"}).headers["x-request-id"]
    assert replaced != "<script>" and len(replaced) == 32


def test_unhandled_errors_return_a_generic_message_with_the_request_id():
    router = APIRouter()

    @router.get("/__boom")
    async def boom():
        raise RuntimeError("secret internal detail")

    app.include_router(router)
    try:
        # No `with`: skips the lifespan (model loading, DB warm-up).
        r = TestClient(app, raise_server_exceptions=False).get("/__boom")
    finally:
        app.router.routes[:] = [route for route in app.router.routes if getattr(route, "path", "") != "/__boom"]
    assert r.status_code == 500
    body = r.json()
    assert "secret internal detail" not in r.text
    assert body["request_id"]
    assert body["detail"].startswith("Something went wrong")


def _prod(**overrides):
    values = {
        "APP_ENV": "production",
        "JWT_SECRET_KEY": "x" * 48,
        "DATABASE_URL": "postgresql+asyncpg://u:p@h/db",
        "CORS_ALLOWED_ORIGINS": "https://app.example.com",
        **overrides,
    }
    return Settings(_env_file=None, **values)


def test_production_config_requires_a_real_secret_and_exact_origins():
    assert _prod().is_production
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        _prod(JWT_SECRET_KEY="")
    with pytest.raises(ValidationError, match="CORS_ALLOWED_ORIGINS"):
        _prod(CORS_ALLOWED_ORIGINS="*")
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        _prod(DATABASE_URL="")


def test_development_config_stays_permissive():
    assert not Settings(_env_file=None, APP_ENV="development").is_production


def test_readiness_is_503_without_a_database(client, monkeypatch):
    monkeypatch.setattr("app.core.database.engine", None)
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["database"] == "not_configured"
