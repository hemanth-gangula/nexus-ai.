import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models.workflow import WorkflowDirection, WorkflowStatus


class TriggerWorkflowRequest(BaseModel):
    workflow_name: str
    workflow_path: str
    payload: dict[str, Any] = {}
    approved: bool = False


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
