import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts.evaluator import AlertEvaluationError
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.alert import AlertEventStatus
from app.models.user import User
from app.repositories.alert_repository import AlertEventRepository, AlertRuleRepository
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.alerts import (
    AcknowledgeAlertEventRequest,
    AlertEventOut,
    AlertRuleOut,
    CreateAlertRuleRequest,
    EvaluateAlertResponse,
    UpdateAlertRuleRequest,
)
from app.email.sender import EmailSender, get_email_sender
from app.services.alert_service import AlertService, InvalidRecipientsError
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _get_email_sender_dependency() -> EmailSender:
    return get_email_sender()


async def _load_dataset_df(session: AsyncSession, dataset_id: uuid.UUID, organization_id: uuid.UUID) -> pd.DataFrame:
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return (
        pd.read_csv(dataset.storage_path)
        if dataset.source_type.value == "csv"
        else pd.read_excel(dataset.storage_path)
    )


@router.post("/datasets/{dataset_id}/rules", response_model=AlertRuleOut, status_code=status.HTTP_201_CREATED)
async def create_alert_rule(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: CreateAlertRuleRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)

    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    service = AlertService(session)
    try:
        rule = await service.create_rule(organization_id, current_user.id, dataset_id, body.model_dump())
    except InvalidRecipientsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.ALERT_RULE_CREATED, current_user, "alert_rule", rule.id,
        {"name": rule.name, "dataset_id": str(dataset_id)}, meta,
    )
    return AlertRuleOut.model_validate(rule)


@router.get("/rules", response_model=list[AlertRuleOut])
async def list_alert_rules(
    organization_id: uuid.UUID,
    dataset_id: uuid.UUID | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    rules = await AlertRuleRepository(session).list_for_org(organization_id, dataset_id)
    return [AlertRuleOut.model_validate(r) for r in rules]


@router.patch("/rules/{rule_id}", response_model=AlertRuleOut)
async def update_alert_rule(
    rule_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: UpdateAlertRuleRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    rule = await AlertRuleRepository(session).get_by_id_for_org(rule_id, organization_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert rule not found")

    service = AlertService(session)
    try:
        rule = await service.update_rule(rule, body.model_dump())
    except InvalidRecipientsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.ALERT_RULE_UPDATED, current_user, "alert_rule", rule.id,
        {"name": rule.name, "changes": body.model_dump(mode="json", exclude_unset=True)}, meta,
    )
    return AlertRuleOut.model_validate(rule)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert_rule(
    rule_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    rule = await AlertRuleRepository(session).get_by_id_for_org(rule_id, organization_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert rule not found")

    rule_name = rule.name
    await AlertService(session).delete_rule(rule)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.ALERT_RULE_DELETED, current_user, "alert_rule", rule_id,
        {"name": rule_name}, meta,
    )


@router.post("/rules/{rule_id}/evaluate", response_model=EvaluateAlertResponse)
async def evaluate_alert_rule(
    rule_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    email_sender: EmailSender = Depends(_get_email_sender_dependency),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    rule = await AlertRuleRepository(session).get_by_id_for_org(rule_id, organization_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert rule not found")

    df = await _load_dataset_df(session, rule.dataset_id, organization_id)

    service = AlertService(session, email_sender=email_sender)
    try:
        triggered, message, observed_value, event = await service.evaluate_rule(rule, df)
    except AlertEvaluationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return EvaluateAlertResponse(
        triggered=triggered,
        message=message,
        observed_value=observed_value,
        event=AlertEventOut.model_validate(event) if event else None,
    )


@router.get("/events", response_model=list[AlertEventOut])
async def list_alert_events(
    organization_id: uuid.UUID,
    status_filter: AlertEventStatus | None = None,
    alert_rule_id: uuid.UUID | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    events = await AlertEventRepository(session).list_for_org(organization_id, status_filter, alert_rule_id)
    return [AlertEventOut.model_validate(e) for e in events]


@router.patch("/events/{event_id}", response_model=AlertEventOut)
async def update_alert_event_status(
    event_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: AcknowledgeAlertEventRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    event = await AlertEventRepository(session).get_by_id_for_org(event_id, organization_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert event not found")

    event = await AlertService(session).set_event_status(event, body.status)
    return AlertEventOut.model_validate(event)
