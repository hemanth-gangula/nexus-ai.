import uuid

import pytest

from app.automation.n8n_client import N8nTriggerError
from app.automation.webhook_security import sign_payload
from app.models.workflow import WorkflowDirection, WorkflowStatus
from app.services.automation_service import AutomationService, InvalidWebhookSignatureError


class FakePoster:
    def __init__(self, response: dict | None = None, raise_error: bool = False):
        self.response = response or {"ok": True}
        self.raise_error = raise_error
        self.calls: list[tuple[str, dict]] = []

    async def post(self, url: str, json: dict) -> dict:
        self.calls.append((url, json))
        if self.raise_error:
            raise N8nTriggerError("simulated connection failure - no n8n instance running")
        return self.response


@pytest.mark.asyncio
async def test_trigger_outbound_without_approval_never_calls_n8n(db_session):
    poster = FakePoster()
    service = AutomationService(db_session, poster)
    execution = await service.trigger_outbound(
        uuid.uuid4(), uuid.uuid4(), "revenue_threshold_alert", "revenue-alert", {"amount": 100}, approved=False
    )
    assert execution.status == WorkflowStatus.PENDING_APPROVAL
    assert poster.calls == []  # never actually triggered


@pytest.mark.asyncio
async def test_trigger_outbound_with_approval_calls_n8n_and_records_success(db_session):
    poster = FakePoster(response={"executionId": "abc123"})
    service = AutomationService(db_session, poster)
    execution = await service.trigger_outbound(
        uuid.uuid4(), uuid.uuid4(), "scheduled_report", "scheduled-report", {"dataset_id": "ds1"}, approved=True
    )
    assert execution.status == WorkflowStatus.SUCCESS
    assert execution.response == {"executionId": "abc123"}
    assert len(poster.calls) == 1


@pytest.mark.asyncio
async def test_trigger_outbound_records_failure_honestly_not_fake_success(db_session):
    poster = FakePoster(raise_error=True)
    service = AutomationService(db_session, poster)
    execution = await service.trigger_outbound(
        uuid.uuid4(), uuid.uuid4(), "anomaly_notification", "anomaly", {}, approved=True
    )
    assert execution.status == WorkflowStatus.FAILED
    assert "simulated connection failure" in execution.error_message


@pytest.mark.asyncio
async def test_trigger_outbound_with_no_poster_configured_records_failure(db_session):
    service = AutomationService(db_session, poster=None)
    execution = await service.trigger_outbound(uuid.uuid4(), uuid.uuid4(), "x", "x", {}, approved=True)
    assert execution.status == WorkflowStatus.FAILED
    assert "not configured" in execution.error_message


@pytest.mark.asyncio
async def test_handle_inbound_webhook_accepts_a_correctly_signed_payload(db_session):
    service = AutomationService(db_session, poster=None)
    secret = "test-secret"
    body = b'{"event": "dataset.ready"}'
    signature = sign_payload(secret, body)

    execution = await service.handle_inbound_webhook(
        uuid.uuid4(), secret, body, signature, "dataset_ready", {"event": "dataset.ready"}
    )
    assert execution.status == WorkflowStatus.SUCCESS
    assert execution.direction == WorkflowDirection.INBOUND


@pytest.mark.asyncio
async def test_handle_inbound_webhook_rejects_an_invalid_signature(db_session):
    service = AutomationService(db_session, poster=None)
    with pytest.raises(InvalidWebhookSignatureError):
        await service.handle_inbound_webhook(
            uuid.uuid4(), "real-secret", b"body", "not-the-real-signature", "x", {}
        )
