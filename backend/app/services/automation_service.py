import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.automation.n8n_client import HttpPoster, N8nTriggerError, build_webhook_url
from app.automation.webhook_security import verify_signature
from app.models.workflow import WorkflowDirection, WorkflowExecution, WorkflowStatus
from app.repositories.workflow_repository import WorkflowRepository


class InvalidWebhookSignatureError(Exception):
    pass


class AutomationService:
    def __init__(self, session: AsyncSession, poster: HttpPoster | None):
        self.session = session
        self.poster = poster
        self.workflows = WorkflowRepository(session)

    async def trigger_outbound(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        workflow_name: str,
        workflow_path: str,
        payload: dict,
        approved: bool,
    ) -> WorkflowExecution:
        """Per spec: 'Do not execute sensitive external actions without user
        authorization.' If the caller hasn't explicitly approved, nothing is
        sent to n8n at all - this is recorded as pending, not silently
        dropped, so the user can see it needed approval and retry with
        approved=true."""
        if not approved:
            execution = WorkflowExecution(
                organization_id=organization_id,
                triggered_by_user_id=user_id,
                workflow_name=workflow_name,
                direction=WorkflowDirection.OUTBOUND,
                status=WorkflowStatus.PENDING_APPROVAL,
                payload=payload,
                error_message="Not executed: requires explicit approval (approved=true).",
            )
            self.workflows.add(execution)
            await self.session.commit()
            return execution

        if self.poster is None:
            execution = WorkflowExecution(
                organization_id=organization_id,
                triggered_by_user_id=user_id,
                workflow_name=workflow_name,
                direction=WorkflowDirection.OUTBOUND,
                status=WorkflowStatus.FAILED,
                payload=payload,
                error_message="N8N_BASE_URL is not configured.",
            )
        else:
            url = build_webhook_url(workflow_path)
            try:
                response = await self.poster.post(url, payload)
                execution = WorkflowExecution(
                    organization_id=organization_id,
                    triggered_by_user_id=user_id,
                    workflow_name=workflow_name,
                    direction=WorkflowDirection.OUTBOUND,
                    status=WorkflowStatus.SUCCESS,
                    payload=payload,
                    response=response,
                )
            except N8nTriggerError as exc:
                # Never claim success when n8n didn't actually respond - a
                # connection failure here (e.g. no n8n instance running) is
                # recorded honestly as a failed execution, not silently
                # swallowed or faked as a success.
                execution = WorkflowExecution(
                    organization_id=organization_id,
                    triggered_by_user_id=user_id,
                    workflow_name=workflow_name,
                    direction=WorkflowDirection.OUTBOUND,
                    status=WorkflowStatus.FAILED,
                    payload=payload,
                    error_message=str(exc),
                )

        self.workflows.add(execution)
        await self.session.commit()
        return execution

    async def approve_pending(
        self, execution: WorkflowExecution, workflow_path: str, approver_id: uuid.UUID | None = None
    ) -> WorkflowExecution:
        """Sends a pending request to n8n with the payload saved when it was
        requested, and records the outcome on that same request, so it can't
        be approved twice. Caller checks it is outbound and pending."""
        execution.decided_by_user_id = approver_id
        execution.decided_at = datetime.now(UTC)
        if self.poster is None:
            execution.status = WorkflowStatus.FAILED
            execution.error_message = "N8N_BASE_URL is not configured."
        else:
            try:
                execution.response = await self.poster.post(build_webhook_url(workflow_path), execution.payload)
                execution.status = WorkflowStatus.SUCCESS
                execution.error_message = ""
            except N8nTriggerError as exc:
                execution.status = WorkflowStatus.FAILED
                execution.error_message = str(exc)
        await self.session.commit()
        return execution

    async def dismiss_pending(
        self, execution: WorkflowExecution, user_id: uuid.UUID, reason: str | None
    ) -> WorkflowExecution:
        """Closes a pending request without running it. Caller checks it is
        outbound and pending, and that the user may dismiss it."""
        execution.status = WorkflowStatus.DISMISSED
        execution.decided_by_user_id = user_id
        execution.decided_at = datetime.now(UTC)
        execution.dismiss_reason = (reason or "").strip() or None
        await self.session.commit()
        return execution

    async def handle_inbound_webhook(
        self,
        organization_id: uuid.UUID,
        webhook_secret: str,
        raw_body: bytes,
        signature: str,
        workflow_name: str,
        payload: dict,
        already_verified: bool = False,
        response: dict | None = None,
        error_message: str | None = None,
    ) -> WorkflowExecution:
        # already_verified: the caller authenticated with an API key instead.
        if not already_verified and not verify_signature(webhook_secret, raw_body, signature):
            raise InvalidWebhookSignatureError("Webhook signature verification failed")

        # Without an action the request is only recorded. With one, the
        # caller has already run it (app.automation.actions) and passes the
        # outcome in, so the history shows what actually happened.
        execution = WorkflowExecution(
            organization_id=organization_id,
            triggered_by_user_id=None,
            workflow_name=workflow_name,
            direction=WorkflowDirection.INBOUND,
            status=WorkflowStatus.FAILED if error_message else WorkflowStatus.SUCCESS,
            payload=payload,
            response=response if response is not None else {"acknowledged": True},
            error_message=error_message or "",
        )
        self.workflows.add(execution)
        await self.session.commit()
        return execution
