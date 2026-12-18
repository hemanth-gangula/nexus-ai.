def test_health_check_returns_ok(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "database_configured" in body
    assert "groq_configured" in body


def test_health_reports_database_not_configured_when_no_url(client, monkeypatch):
    # Explicitly simulate an unconfigured DATABASE_URL rather than relying on
    # the ambient dev environment lacking one - backend/.env now holds a
    # real Neon connection string for local development, so this test must
    # force the unconfigured case itself to stay meaningful.
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "database_url", "")
    response = client.get("/api/v1/health")
    assert response.json()["database_configured"] is False
