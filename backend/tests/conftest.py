from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base, get_db, get_session_factory
from app.main import app

# Imported so every model registers on Base.metadata before create_all runs.
from app.models import (  # noqa: F401
    agent_chat,
    ai_eval_schedule,
    report_schedule,
    ai_observability,
    alert,
    api_key,
    chat,
    audit_log,
    dashboard,
    dataset,
    document,
    invitation,
    membership,
    ml_model,
    notification,
    organization,
    password_reset,
    rag_evaluation,
    refresh_token,
    report,
    saved_analysis,
    stored_file,
    user,
    workflow,
)


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
async def db_session():
    # SQLite is used ONLY for isolated tests, per project rules - the real
    # application database remains Neon PostgreSQL.
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as session:
        yield session
    await engine.dispose()


@pytest.fixture()
async def async_client(db_session):
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db

    @asynccontextmanager
    async def _shared_session():
        yield db_session

    # Background tasks open their own session; in tests they share the test one.
    app.dependency_overrides[get_session_factory] = lambda: _shared_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _rate_limits_off_by_default():
    # Every test client shares one "IP", so the auth limit (10/min) would
    # throttle ordinary tests that register several accounts. Tests that
    # exercise rate limiting turn it back on via the `rate_limits_on` fixture.
    from app.security.rate_limit import limiter

    previous = limiter.enabled
    limiter.enabled = False
    limiter.reset()
    yield
    limiter.enabled = previous
    limiter.reset()


@pytest.fixture()
def rate_limits_on():
    from app.security.rate_limit import limiter

    limiter.enabled = True
    limiter.reset()
    yield limiter


class FakeSlack:
    """Records Slack posts instead of sending them. `reply` sets the outcome."""

    def __init__(self):
        self.posts: list[tuple[str, dict]] = []
        self.reply = None

    async def post(self, webhook_url, payload):
        from app.alerts.slack import SlackResult

        self.posts.append((webhook_url, payload))
        return self.reply or SlackResult(True)


@pytest.fixture(autouse=True)
def slack_outbox(monkeypatch):
    # No test ever posts to a real Slack webhook.
    box = FakeSlack()
    monkeypatch.setattr("app.alerts.slack.get_slack_sender", lambda: box)
    return box
