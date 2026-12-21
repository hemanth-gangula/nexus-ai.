import time
import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai.groq_client import ChatClient, get_chat_client
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.ai import AskRequest, AskResponseOut
from app.observability.checks import evaluate_nl_sql
from app.observability.recording import record_failure, traced
from app.services.ai_observability_service import AIObservabilityService
from app.services.ai_service import AiService
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.security.rate_limit import AI_LIMIT, limiter

router = APIRouter(prefix="/ai", tags=["ai"])


def _get_chat_client_dependency() -> ChatClient | None:
    return get_chat_client()


@router.post("/datasets/{dataset_id}/ask", response_model=AskResponseOut)
@limiter.limit(AI_LIMIT)  # each call spends real Groq quota
async def ask_dataset(
    request: Request,
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: AskRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    chat_client: ChatClient | None = Depends(_get_chat_client_dependency),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)

    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    df = (
        pd.read_csv(dataset.storage_path)
        if dataset.source_type.value == "csv"
        else pd.read_excel(dataset.storage_path)
    )
    columns = [{"name": c.name, "inferred_type": c.inferred_type} for c in dataset.columns]

    client, trace = traced(chat_client)
    service = AiService(client)
    obs = AIObservabilityService(session)
    started = time.perf_counter()
    try:
        # Blocking LLM/HTTP work runs in a worker thread, off the event loop.
        result = await run_in_threadpool(service.ask, df, columns, body.question)
    except Exception as exc:
        http_error = await record_failure(
            obs, exc, organization_id=organization_id, user_id=current_user.id, kind="nl_sql",
            dataset_id=dataset_id, question=body.question, trace=trace,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        if http_error is not None:
            raise http_error from exc
        raise
    latency_ms = int((time.perf_counter() - started) * 1000)

    checks, grounding = evaluate_nl_sql(result)
    if result.get("blocked"):
        outcome = "blocked"
    elif result.get("sql_rejected"):
        outcome = "sql_rejected"
    elif result.get("execution_failed"):
        outcome = "execution_failed"
    else:
        outcome = "answered"
    interaction = await obs.record_interaction(
        organization_id=organization_id,
        user_id=current_user.id,
        kind="nl_sql",
        dataset_id=dataset_id,
        question=body.question,
        outcome=outcome,
        trace=trace,
        total_latency_ms=latency_ms,
        answer=result.get("explanation"),
        generated_sql=result.get("validated_sql") or result.get("generated_sql"),
        error_message=result.get("rejection_reason") or result.get("execution_error"),
        checks=checks,
        grounding=grounding,
    )
    return AskResponseOut(**result, interaction_id=interaction.id, checks=checks, grounding=grounding)
