import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.automation.n8n_client import HttpPoster, get_n8n_poster
from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.automation import TriggerWorkflowRequest, WorkflowExecutionOut
from app.services.automation_service import AutomationService, InvalidWebhookSignatureError
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta

router = APIRouter(prefix="/automation", tags=["automation"])
settings = get_settings()


def _get_n8n_poster_dependency() -> HttpPoster | None:
    return get_n8n_poster()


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
    service = AutomationService(session, poster)
    execution = await service.trigger_outbound(
        organization_id, current_user.id, body.workflow_name, body.workflow_path, body.payload, body.approved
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
    """No bearer auth - external callers (n8n, or anything else) authenticate
    via HMAC signature instead, exactly like a real inbound webhook. The
    signature is computed over the exact raw request bytes, so the body
    must be read raw before any JSON parsing."""
    raw_body = await request.body()
    signature = request.headers.get("X-Webhook-Signature", "")

    try:
        body = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON body") from exc

    workflow_name = body.get("workflow_name", "unknown")
    payload = body.get("payload", {})

    service = AutomationService(session, poster=None)
    try:
        execution = await service.handle_inbound_webhook(
            organization_id, settings.n8n_webhook_secret, raw_body, signature, workflow_name, payload
        )
    except InvalidWebhookSignatureError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    return WorkflowExecutionOut.model_validate(execution)
