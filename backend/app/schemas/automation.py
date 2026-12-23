import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models.workflow import WorkflowDirection, WorkflowStatus


class TriggerWorkflowRequest(BaseModel):
    workflow_name: str
    # Ignored: the server decides the n8n webhook path for each workflow
    # (app/automation/catalog.py). Still accepted so older clients don't break.
    workflow_path: str | None = None
    payload: dict[str, Any] = {}
    approved: bool = False


class WorkflowDefinitionOut(BaseModel):
    name: str
    title: str
    description: str
    path: str
    template: str


class N8nStatusOut(BaseModel):
    configured: bool
    reachable: bool
    detail: str


class InboundWebhookRequest(BaseModel):
    workflow_name: str
    payload: dict[str, Any] = {}


class WorkflowExecutionOut(BaseModel):
    id: uuid.UUID
    workflow_name: str
    direction: WorkflowDirection
    status: WorkflowStatus
    payload: dict[str, Any]
    response: dict[str, Any] | None
    error_message: str
    created_at: datetime

    model_config = {"from_attributes": True}
