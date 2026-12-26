"""Running an AI evaluation suite and storing the run: shared by the "Run"
button and scheduled runs."""

import asyncio
import json
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.groq_client import ChatClient
from app.ai_eval.golden_set import SUITE_NAME
from app.ai_eval.rag_golden_set import RAG_SUITE_NAME
from app.ai_eval.rag_runner import run_rag_golden_suite
from app.ai_eval.runner import run_golden_suite
from app.models.ai_observability import AIEvalResult, AIEvalRun
from app.services.ai_observability_service import llm_call_rows

SUITES = {SUITE_NAME: "Data questions", RAG_SUITE_NAME: "Document answers"}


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


async def run_and_store(
    session: AsyncSession,
    organization_id: uuid.UUID,
    suite_name: str,
    chat_client: ChatClient,
    *,
    triggered_by_user_id: uuid.UUID | None = None,
    schedule_id: uuid.UUID | None = None,
) -> AIEvalRun:
    """Runs the suite against the live model and adds the run, its results and
    its LLM calls to the session (flushed, not committed)."""
    started_at = datetime.now(UTC)
    started = time.perf_counter()
    runner = run_rag_golden_suite if suite_name == RAG_SUITE_NAME else run_golden_suite
    suite = await asyncio.to_thread(runner, chat_client)
    models_used = sorted({c.model for c in suite.trace.calls}) or [getattr(chat_client, "model", "unknown")]
    errored = [r for r in suite.results if r.reason.startswith("error:")]

    run = AIEvalRun(
        created_at=started_at,
        organization_id=organization_id,
        triggered_by_user_id=triggered_by_user_id,
        schedule_id=schedule_id,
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
    await session.flush()
    return run
