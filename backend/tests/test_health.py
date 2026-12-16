def test_health_check_returns_ok(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "database_configured" in body
    assert "groq_configured" in body


def test_health_reports_database_not_configured_when_no_url(client, monkeypatch):
    # No DATABASE_URL is set in this test environment, so the health check
    # must honestly report that — never fabricate a "connected" status.
    response = client.get("/api/v1/health")
    assert response.json()["database_configured"] is False
