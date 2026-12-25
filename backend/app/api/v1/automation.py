import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.automation.actions import ACTIONS, ActionError, run_action
from app.automation.catalog import WORKFLOWS
from app.email.sender import EmailSender, get_email_sender
from app.automation.n8n_client import HttpPoster, check_n8n, get_n8n_poster
from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.user_repository import UserRepository
from app.security.api_keys import is_api_key
from app.services.api_key_service import ApiKeyService
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.automation import (
    DismissRequest,
    N8nStatusOut,
    TriggerWorkflowRequest,
    WorkflowDefinitionOut,
    WorkflowExecutionOut,
)
from app.services.automation_service import AutomationService, InvalidWebhookSignatureError
from app.models.membership import OrgRole
from app.models.workflow import WorkflowDirection, WorkflowStatus
from app.security.rbac import require_org_role, role_at_least
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/automation", tags=["automation"])
settings = get_settings()


def _get_n8n_poster_dependency() -> HttpPoster | None:
    return get_n8n_poster()


def _get_email_sender_dependency() -> EmailSender:
    return get_email_sender()


@router.get("/actions")
async def list_actions(organization_id: uuid.UUID, current_user: User = Depends(get_current_user)):
    """What an inbound webhook can ask the app to do (`action` in the body)."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    return [{"name": name, "description": description} for name, description in ACTIONS.items()]


@router.get("/workflows", response_model=list[WorkflowDefinitionOut])
async def list_workflows(organization_id: uuid.UUID, current_user: User = Depends(get_current_user)):
    """The workflows this server can start, each tied to a template in workflows/n8n/."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    return [WorkflowDefinitionOut(**w.__dict__) for w in WORKFLOWS.values()]


@router.get("/status", response_model=N8nStatusOut)
async def n8n_status(organization_id: uuid.UUID, current_user: User = Depends(get_current_user)):
    """Whether n8n is reachable right now. The address is shown to admins only."""
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)
    result = await check_n8n()
    if not role_at_least(membership.role, OrgRole.ADMIN):
        result["detail"] = "Connected to n8n." if result["reachable"] else "n8n isn't reachable. Ask an admin to check it."
    return N8nStatusOut(**result)


@router.post("/trigger", response_model=WorkflowExecutionOut, status_code=status.HTTP_201_CREATED)
async def trigger_workflow(
    organization_id: uuid.UUID,
    body: TriggerWorkflowRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
    poster: HttpPoster | None = Depends(_get_n8n_poster_dependency),
):
    # Requesting a trigger only records it as pending_approval (analyst);
    # actually approving it sends a real request to an external system,
    # which is an admin decision.
    require_org_role(current_user, organization_id, OrgRole.ADMIN if body.approved else OrgRole.ANALYST)
    workflow = WORKFLOWS.get(body.workflow_name)
    if workflow is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown workflow '{body.workflow_name}'. Choose one of: {', '.join(WORKFLOWS)}.",
        )
    # Templates put dataset_id into API URLs, so it must be a dataset of this organization.
    if "dataset_id" in body.payload:
        try:
            dataset_uuid = uuid.UUID(str(body.payload["dataset_id"]))
        except ValueError:
            dataset_uuid = None
        if dataset_uuid is None or await DatasetRepository(session).get_by_id_for_org(dataset_uuid, organization_id) is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="dataset_id is not a dataset in this organization")
        body.payload["dataset_id"] = str(dataset_uuid)
    service = AutomationService(session, poster)
    execution = await service.trigger_outbound(
        organization_id, current_user.id, workflow.name, workflow.path, body.payload, body.approved
    )
    action = AuditAction.WORKFLOW_TRIGGERED if body.approved else AuditAction.WORKFLOW_TRIGGER_REQUESTED
    await AuditService(session).record_and_commit(
        organization_id, action, current_user, "workflow_execution", execution.id,
        {"workflow_name": body.workflow_name, "status": execution.status.value}, meta,
    )
    return WorkflowExecutionOut.model_validate(execution)


@router.post("/executions/{execution_id}/approve", response_model=WorkflowExecutionOut)
async def approve_execution(
    execution_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
    poster: HttpPoster | None = Depends(_get_n8n_poster_dependency),
):
    """An admin approves a pending request (from the Automation page or the
    AI agents). It is sent with the payload saved at request time."""
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    execution = await WorkflowRepository(session).get_for_org(execution_id, organization_id)
    if execution is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")
    if execution.direction != WorkflowDirection.OUTBOUND or execution.status != WorkflowStatus.PENDING_APPROVAL:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This request isn't waiting for approval.")
    workflow = WORKFLOWS.get(execution.workflow_name)
    if workflow is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This workflow is no longer available.")
    execution = await AutomationService(session, poster).approve_pending(execution, workflow.path, current_user.id)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.WORKFLOW_TRIGGERED, current_user, "workflow_execution", execution.id,
        {"workflow_name": execution.workflow_name, "status": execution.status.value, "approved_request": True}, meta,
    )
    return WorkflowExecutionOut.model_validate(execution)


@router.post("/executions/{execution_id}/dismiss", response_model=WorkflowExecutionOut)
async def dismiss_execution(
    execution_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: DismissRequest | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Closes a pending request without running it: an admin turns it down,
    or the person who asked withdraws it. It stays in the history."""
    membership = require_org_role(current_user, organization_id, OrgRole.ANALYST)
    execution = await WorkflowRepository(session).get_for_org(execution_id, organization_id)
    if execution is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")
    own_request = execution.triggered_by_user_id == current_user.id
    if not own_request and not role_at_least(membership.role, OrgRole.ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only admins can dismiss other people's requests."
        )
    if execution.direction != WorkflowDirection.OUTBOUND or execution.status != WorkflowStatus.PENDING_APPROVAL:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This request isn't waiting for approval.")

    reason = body.reason if body else None
    execution = await AutomationService(session, poster=None).dismiss_pending(execution, current_user.id, reason)
    if execution.triggered_by_user_id and not own_request:
        title = WORKFLOWS[execution.workflow_name].title if execution.workflow_name in WORKFLOWS else execution.workflow_name
        NotificationService(session).notify_user(
            organization_id,
            execution.triggered_by_user_id,
            kind="workflow.request_dismissed",
            title=f"Request dismissed: {title}",
            body=execution.dismiss_reason or "An admin dismissed your request without running it.",
            link="/dashboard/automation",
        )
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.WORKFLOW_REQUEST_DISMISSED, current_user, "workflow_execution", execution.id,
        {"workflow_name": execution.workflow_name, "withdrawn_by_requester": own_request,
         "reason": execution.dismiss_reason}, meta,
    )
    return WorkflowExecutionOut.model_validate(execution)


@router.get("/history", response_model=list[WorkflowExecutionOut])
async def workflow_history(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    executions = await WorkflowRepository(session).list_for_org(organization_id)
    return [WorkflowExecutionOut.model_validate(e) for e in executions]


@router.post("/webhooks/{organization_id}", response_model=WorkflowExecutionOut, status_code=status.HTTP_201_CREATED)
async def receive_webhook(
    organization_id: uuid.UUID,
    request: Request,
    session: AsyncSession = Depends(get_db),
    email_sender: EmailSender = Depends(_get_email_sender_dependency),
    meta: RequestMeta = Depends(get_request_meta),
):
    """External callers (n8n, or anything else) authenticate one of two ways:
    - `Authorization: Bearer nxk_...`: an API key of this organization with
      the analyst role or higher;
    - `X-Webhook-Signature`: HMAC-SHA256 of the exact raw body with
      N8N_WEBHOOK_SECRET, so the body is read raw before any JSON parsing."""
    raw_body = await request.body()
    signature = request.headers.get("X-Webhook-Signature", "")
    authorization = request.headers.get("authorization", "")
    key_verified = False
    user = None
    if authorization.lower().startswith("bearer ") and is_api_key(authorization[7:]):
        found = await ApiKeyService(session).authenticate(authorization[7:])
        user = await UserRepository(session).get_by_id(found[0]) if found else None
        if user is None or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
        user.api_key_scope = found[1]
        require_org_role(user, organization_id, OrgRole.ANALYST)
        key_verified = True

    try:
        body = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body") from exc

    if not isinstance(body, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Body must be a JSON object")
    workflow_name = str(body.get("workflow_name") or "unknown")[:255]
    payload = body.get("payload") or {}
    action = body.get("action")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="payload must be a JSON object")

    service = AutomationService(session, poster=None)
    if not action:
        try:
            execution = await service.handle_inbound_webhook(
                organization_id,
                settings.n8n_webhook_secret,
                raw_body,
                signature,
                workflow_name,
                payload,
                already_verified=key_verified,
            )
        except InvalidWebhookSignatureError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        return WorkflowExecutionOut.model_validate(execution)

    # Actions change things in the app, so they run as a person: the API key's
    # user, with the key's role. The shared signing secret isn't enough.
    if not key_verified or user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Running an action needs an organization API key (Authorization: Bearer nxk_...).",
        )
    action = str(action)[:50]
    recorded_payload = {**payload, "action": action}
    try:
        result = await run_action(session, user, organization_id, action, payload, email_sender)
    except ActionError as exc:
        await session.rollback()
        await service.handle_inbound_webhook(
            organization_id, "", raw_body, "", workflow_name, recorded_payload,
            already_verified=True, response={"action": action}, error_message=exc.message,
        )
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    execution = await service.handle_inbound_webhook(
        organization_id, "", raw_body, "", workflow_name, recorded_payload,
        already_verified=True, response={"action": action, "result": result},
    )
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.AUTOMATION_ACTION_RUN, user, "workflow_execution", execution.id,
        {"action": action, "workflow_name": workflow_name}, meta,
    )
    return WorkflowExecutionOut.model_validate(execution)
