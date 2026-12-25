import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.automation.catalog import WORKFLOWS
from app.automation.n8n_client import HttpPoster, check_n8n, get_n8n_poster
from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.security.api_keys import is_api_key
from app.services.api_key_service import ApiKeyService
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.automation import (
    N8nStatusOut,
    TriggerWorkflowRequest,
    WorkflowDefinitionOut,
    WorkflowExecutionOut,
)
from app.services.automation_service import AutomationService, InvalidWebhookSignatureError
from app.models.membership import OrgRole
from app.security.rbac import require_org_role, role_at_least
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta

router = APIRouter(prefix="/automation", tags=["automation"])
settings = get_settings()


def _get_n8n_poster_dependency() -> HttpPoster | None:
    return get_n8n_poster()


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

    workflow_name = body.get("workflow_name", "unknown")
    payload = body.get("payload", {})

    service = AutomationService(session, poster=None)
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
