"""AI evaluation & observability endpoints (Module 13).

Who can see what: the dashboard, the interaction list and evaluation runs
are for admins and owners (they include other members' questions). Each
member can read and rate their own interactions.
"""

import json
import time
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai.groq_client import ChatClient, get_chat_client
from app.ai_eval.golden_set import SUITE_NAME
from app.ai_eval.rag_golden_set import RAG_SUITE_NAME
from app.ai_eval.rag_runner import run_rag_golden_suite
from app.ai_eval.runner import run_golden_suite
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ai_observability import AIEvalResult, AIEvalRun
from app.models.membership import OrgRole
from app.models.user import User
from app.schemas.ai_observability import (
    EvalRunDetailOut,
    EvalRunOut,
    FeedbackRequest,
    InteractionDetailOut,
    InteractionOut,
    InteractionPageOut,
)
from app.security.rate_limit import limiter
from app.security.rbac import require_org_role, role_at_least
from app.services.ai_observability_service import AIObservabilityService, llm_call_rows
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

    started_at = datetime.now(UTC)
    started = time.perf_counter()
    runner = run_rag_golden_suite if suite_name == RAG_SUITE_NAME else run_golden_suite
    suite = await run_in_threadpool(runner, chat_client)
    models_used = sorted({c.model for c in suite.trace.calls}) or [getattr(chat_client, "model", "unknown")]
    errored = [r for r in suite.results if r.reason.startswith("error:")]

    run = AIEvalRun(
        created_at=started_at,
        organization_id=organization_id,
        triggered_by_user_id=current_user.id,
        suite=suite_name,
        model=", ".join(models_used)[:100],
        status="failed" if len(errored) == len(suite.results) else "completed",
        case_count=len(suite.results),
        passed_count=sum(r.passed for r in suite.results),
        metrics={**suite.metrics, "duration_ms": int((time.perf_counter() - started) * 1000)},
        error_message=errored[0].reason[:1000] if errored else None,
        completed_at=datetime.now(UTC),
    )
    session.add(run)
    await session.flush()
    session.add_all(
        AIEvalResult(
            run_id=run.id,
            position=r.position,
            case_id=r.case.id,
            category=r.case.category,
            question=r.case.question,
            passed=r.passed,
            reason=r.reason,
            generated_sql=getattr(r, "generated_sql", None),
            actual_rows_preview=_jsonable(_result_preview(r)),
            expected=_jsonable(r.expected),
            groundedness_score=r.groundedness_score,
            latency_ms=r.latency_ms,
            total_tokens=r.total_tokens,
        )
        for r in suite.results
    )
    session.add_all(llm_call_rows(suite.trace, organization_id, eval_run_id=run.id))
    AuditService(session).record(
        organization_id, AuditAction.AI_EVALUATION_RUN, current_user, "ai_eval_run", run.id,
        {"suite": suite_name, "passed": run.passed_count, "cases": run.case_count}, meta,
    )
    await session.commit()
    run = await AIObservabilityService(session).get_eval_run(organization_id, run.id)
    return EvalRunDetailOut.model_validate(run)


def _result_preview(r) -> list[dict] | None:
    """Result rows for a data question; the answer and its sources for a document question."""
    if hasattr(r, "actual_rows"):
        return r.actual_rows
    if r.answer is None:
        return None
    return [{"answer": r.answer, "cited_sources": r.cited_sources, "retrieved_sources": r.retrieved_sources}]


def _jsonable(value):
    """Result rows can hold pandas Timestamps/numpy scalars; store them as JSON-safe values."""
    return None if value is None else json.loads(json.dumps(value, default=str))
