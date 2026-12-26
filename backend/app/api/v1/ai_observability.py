"""AI evaluation & observability endpoints (Module 13).

Who can see what: the dashboard, the interaction list and evaluation runs
are for admins and owners (they include other members' questions). Each
member can read and rate their own interactions.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.groq_client import ChatClient, get_chat_client
from app.ai_eval.golden_set import SUITE_NAME
from app.ai_eval.rag_golden_set import RAG_SUITE_NAME
from app.api.deps import get_current_user
from app.reporting.schedule_time import InvalidScheduleError, check_schedule
from app.services.ai_eval_schedule_service import EvalScheduleService, _aware
from app.services.ai_eval_schedule_service import description as schedule_description
from app.services.ai_eval_service import run_and_store
from app.core.database import get_db
from app.models.membership import OrgRole
from app.models.user import User
from app.schemas.ai_observability import (
    EvalRunDetailOut,
    EvalRunOut,
    EvalScheduleIn,
    EvalScheduleOut,
    FeedbackRequest,
    InteractionDetailOut,
    InteractionOut,
    InteractionPageOut,
)
from app.security.rate_limit import limiter
from app.security.rbac import require_org_role, role_at_least
from app.services.ai_observability_service import AIObservabilityService
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta

router = APIRouter(prefix="/ai-observability", tags=["ai-observability"])


def _get_chat_client_dependency() -> ChatClient | None:
    return get_chat_client()


@router.get("/summary")
async def summary(
    organization_id: uuid.UUID,
    days: int = Query(7, ge=1, le=90),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    chat_client: ChatClient | None = Depends(_get_chat_client_dependency),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    data = await AIObservabilityService(session).summary(organization_id, days)
    model_status = getattr(chat_client, "model_status", None)
    data["models"] = model_status() if model_status else []
    data["groq_configured"] = chat_client is not None
    return data


@router.get("/interactions", response_model=InteractionPageOut)
async def list_interactions(
    organization_id: uuid.UUID,
    kind: str | None = Query(None, pattern="^(nl_sql|agents|rag)$"),
    outcome: str | None = Query(None, max_length=30),
    flagged: bool = False,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    items, total = await AIObservabilityService(session).list_interactions(
        organization_id, kind, outcome, flagged, limit, offset
    )
    return InteractionPageOut(
        items=[InteractionOut.model_validate(i) for i in items], total=total, limit=limit, offset=offset
    )


async def _own_or_admin_interaction(session, current_user, organization_id, interaction_id, *, owner_only=False):
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)
    interaction = await AIObservabilityService(session).get_interaction(organization_id, interaction_id)
    is_owner = interaction is not None and interaction.user_id == current_user.id
    if interaction is None or (not is_owner and (owner_only or not role_at_least(membership.role, OrgRole.ADMIN))):
        # 404 rather than 403: don't confirm another member's interaction exists.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Interaction not found")
    return interaction


@router.get("/interactions/{interaction_id}", response_model=InteractionDetailOut)
async def get_interaction(
    interaction_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    interaction = await _own_or_admin_interaction(session, current_user, organization_id, interaction_id)
    return InteractionDetailOut.model_validate(interaction)


@router.post("/interactions/{interaction_id}/feedback", response_model=InteractionOut)
async def give_feedback(
    interaction_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: FeedbackRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    # Only the person who asked rates the answer.
    interaction = await _own_or_admin_interaction(
        session, current_user, organization_id, interaction_id, owner_only=True
    )
    updated = await AIObservabilityService(session).set_feedback(interaction, body.rating, body.comment)
    return InteractionOut.model_validate(updated)


@router.get("/eval-runs", response_model=list[EvalRunOut])
async def list_eval_runs(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    return [EvalRunOut.model_validate(r) for r in await AIObservabilityService(session).list_eval_runs(organization_id)]


@router.get("/eval-runs/{run_id}", response_model=EvalRunDetailOut)
async def get_eval_run(
    run_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    run = await AIObservabilityService(session).get_eval_run(organization_id, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation run not found")
    return EvalRunDetailOut.model_validate(run)


@router.post("/eval-runs", response_model=EvalRunDetailOut, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/hour")  # one run spends up to ~22 LLM requests of the daily quota
async def create_eval_run(
    request: Request,
    organization_id: uuid.UUID,
    suite_name: str = Query(SUITE_NAME, alias="suite", pattern=f"^({SUITE_NAME}|{RAG_SUITE_NAME})$"),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    chat_client: ChatClient | None = Depends(_get_chat_client_dependency),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    if chat_client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI is not configured on this deployment (no GROQ_API_KEY), so there is nothing to evaluate.",
        )

    run = await run_and_store(session, organization_id, suite_name, chat_client, triggered_by_user_id=current_user.id)
    AuditService(session).record(
        organization_id, AuditAction.AI_EVALUATION_RUN, current_user, "ai_eval_run", run.id,
        {"suite": suite_name, "passed": run.passed_count, "cases": run.case_count}, meta,
    )
    await session.commit()
    run = await AIObservabilityService(session).get_eval_run(organization_id, run.id)
    return EvalRunDetailOut.model_validate(run)


# ---------- Scheduled evaluation runs ----------

_SUITE_PATTERN = f"^({SUITE_NAME}|{RAG_SUITE_NAME})$"


def _schedule_out(schedule) -> EvalScheduleOut:
    return EvalScheduleOut(
        id=schedule.id, suite=schedule.suite, frequency=schedule.frequency, weekday=schedule.weekday,
        day_of_month=schedule.day_of_month, hour=schedule.hour, minute=schedule.minute, timezone=schedule.timezone,
        description=schedule_description(schedule), is_active=schedule.is_active,
        next_run_at=_aware(schedule.next_run_at), last_run_at=_aware(schedule.last_run_at),
        last_status=schedule.last_status, last_error=schedule.last_error, last_run_id=schedule.last_run_id,
    )


@router.get("/eval-schedules", response_model=list[EvalScheduleOut])
async def list_eval_schedules(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    return [_schedule_out(s) for s in await EvalScheduleService(session).list_for_org(organization_id)]


@router.put("/eval-schedules/{suite}", response_model=EvalScheduleOut)
async def save_eval_schedule(
    organization_id: uuid.UUID,
    body: EvalScheduleIn,
    suite: str = Path(pattern=_SUITE_PATTERN),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Creates or replaces the suite's schedule (admins)."""
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    try:
        check_schedule(body.frequency, body.hour, body.minute, body.weekday, body.day_of_month, body.timezone)
    except InvalidScheduleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    schedule = await EvalScheduleService(session).save(
        organization_id, suite, current_user.id,
        frequency=body.frequency, hour=body.hour, minute=body.minute,
        weekday=body.weekday if body.frequency == "weekly" else None,
        day_of_month=body.day_of_month if body.frequency == "monthly" else None,
        timezone=body.timezone, is_active=body.is_active,
    )
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.AI_EVAL_SCHEDULE_SAVED, current_user, "ai_eval_schedule", schedule.id,
        {"suite": suite, "schedule": schedule_description(schedule), "is_active": body.is_active}, meta,
    )
    return _schedule_out(schedule)


@router.delete("/eval-schedules/{suite}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_eval_schedule(
    organization_id: uuid.UUID,
    suite: str = Path(pattern=_SUITE_PATTERN),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    schedule = await EvalScheduleService(session).get(organization_id, suite)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This suite has no schedule")
    schedule_id = schedule.id
    await session.delete(schedule)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.AI_EVAL_SCHEDULE_DELETED, current_user, "ai_eval_schedule", schedule_id,
        {"suite": suite}, meta,
    )
