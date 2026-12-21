"""Glue for the AI endpoints: wrap the chat client for tracing, and turn
"every model is rate-limited" into a clean 429 that is still recorded."""

import uuid

from fastapi import HTTPException, status

from app.ai.groq_client import AIQuotaExceededError, ChatClient
from app.observability.tracing import LLMTrace, TracingChatClient
from app.services.ai_observability_service import AIObservabilityService


def traced(chat_client: ChatClient | None) -> tuple[ChatClient | None, LLMTrace]:
    trace = LLMTrace()
    return (TracingChatClient(chat_client, trace) if chat_client is not None else None), trace


async def record_failure(
    obs: AIObservabilityService,
    exc: Exception,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    kind: str,
    dataset_id: uuid.UUID | None,
    question: str,
    trace: LLMTrace,
    latency_ms: int,
) -> HTTPException | None:
    """Records the failed interaction. Returns the HTTP error to raise for a
    quota failure, or None to let the original exception propagate."""
    quota = isinstance(exc, AIQuotaExceededError)
    await obs.record_interaction(
        organization_id=organization_id,
        user_id=user_id,
        kind=kind,
        dataset_id=dataset_id,
        question=question,
        outcome="rate_limited" if quota else "error",
        trace=trace,
        total_latency_ms=latency_ms,
        error_message=str(exc) if quota else f"{type(exc).__name__}: {exc}"[:2000],
    )
    if quota:
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(int(exc.retry_after_seconds or 60))},
        )
    return None
