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

router = APIRouter(prefix="/automation", tags=["automation"])
settings = get_settings()


def _require_membership(current_user: User, organization_id: uuid.UUID):
    if not any(m.organization_id == organization_id for m in current_user.memberships):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a member of this organization"
        )


def _get_n8n_poster_dependency() -> HttpPoster | None:
    return get_n8n_poster()


@router.post("/trigger", response_model=WorkflowExecutionOut, status_code=status.HTTP_201_CREATED)
async def trigger_workflow(
    organization_id: uuid.UUID,
    body: TriggerWorkflowRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    poster: HttpPoster | None = Depends(_get_n8n_poster_dependency),
):
    _require_membership(current_user, organization_id)
    service = AutomationService(session, poster)
    execution = await service.trigger_outbound(
        organization_id, current_user.id, body.workflow_name, body.workflow_path, body.payload, body.approved
    )
    return WorkflowExecutionOut.model_validate(execution)


@router.get("/history", response_model=list[WorkflowExecutionOut])
async def workflow_history(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)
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
