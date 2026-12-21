"""Persistence and reporting for AI observability (Module 13)."""

import math
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.ai_observability import AIEvalRun, AIInteraction, AILLMCall
from app.observability.checks import overall_passed
from app.observability.tracing import LLMTrace

ANSWER_PREVIEW_CHARS = 2000
# Summaries are computed in Python over the window's rows; this cap keeps a
# very busy org's dashboard bounded (and is reported when hit).
SUMMARY_ROW_CAP = 20_000


def _now() -> datetime:
    return datetime.now(UTC)


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile; None for no data."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def llm_call_rows(
    trace: LLMTrace, organization_id: uuid.UUID, interaction_id=None, eval_run_id=None
) -> list[AILLMCall]:
    base = _now()
    return [
        AILLMCall(
            # Distinct, ordered timestamps (server defaults would tie in one transaction).
            created_at=base + timedelta(microseconds=i),
            organization_id=organization_id,
            interaction_id=interaction_id,
            eval_run_id=eval_run_id,
            purpose=c.purpose,
            model=c.model,
            fallback_from=c.fallback_from,
            status=c.status,
            latency_ms=c.latency_ms,
            prompt_tokens=c.prompt_tokens,
            completion_tokens=c.completion_tokens,
            total_tokens=c.total_tokens,
            error_message=c.error_message,
            response_preview=c.response_preview,
        )
        for i, c in enumerate(trace.calls)
    ]


class AIObservabilityService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def record_interaction(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        kind: str,
        dataset_id: uuid.UUID | None,
        question: str,
        outcome: str,
        trace: LLMTrace,
        total_latency_ms: int,
        answer: str | None = None,
        generated_sql: str | None = None,
        error_message: str | None = None,
        checks: list[dict] | None = None,
        grounding: dict | None = None,
    ) -> AIInteraction:
        checks = checks or []
        interaction = AIInteraction(
            created_at=_now(),
            organization_id=organization_id,
            user_id=user_id,
            kind=kind,
            dataset_id=dataset_id,
            question=question,
            outcome=outcome,
            answer_preview=(answer or None) and answer[:ANSWER_PREVIEW_CHARS],
            generated_sql=generated_sql,
            error_message=error_message,
            total_latency_ms=total_latency_ms,
            llm_call_count=len(trace.calls),
            prompt_tokens=trace.sum_of("prompt_tokens"),
            completion_tokens=trace.sum_of("completion_tokens"),
            total_tokens=trace.total_tokens,
            checks=checks,
            checks_passed=overall_passed(checks),
            grounding=grounding,
            groundedness_score=(grounding or {}).get("score"),
        )
        self.session.add(interaction)
        await self.session.flush()
        self.session.add_all(llm_call_rows(trace, organization_id, interaction_id=interaction.id))
        await self.session.commit()
        return interaction

    async def get_interaction(self, organization_id: uuid.UUID, interaction_id: uuid.UUID) -> AIInteraction | None:
        result = await self.session.execute(
            select(AIInteraction)
            .where(AIInteraction.id == interaction_id, AIInteraction.organization_id == organization_id)
            .options(selectinload(AIInteraction.llm_calls))
        )
        return result.scalar_one_or_none()

    async def set_feedback(self, interaction: AIInteraction, rating: int, comment: str | None) -> AIInteraction:
        interaction.feedback_rating = rating
        interaction.feedback_comment = comment
        interaction.feedback_at = _now()
        await self.session.commit()
        return interaction

    async def list_interactions(
        self,
        organization_id: uuid.UUID,
        kind: str | None = None,
        outcome: str | None = None,
        flagged_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AIInteraction], int]:
        stmt = select(AIInteraction).where(AIInteraction.organization_id == organization_id)
        if kind:
            stmt = stmt.where(AIInteraction.kind == kind)
        if outcome:
            stmt = stmt.where(AIInteraction.outcome == outcome)
        if flagged_only:
            # Failed an automatic check, or the asker marked it unhelpful.
            stmt = stmt.where((AIInteraction.checks_passed.is_(False)) | (AIInteraction.feedback_rating == -1))
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = await self.session.execute(
            stmt.order_by(AIInteraction.created_at.desc()).limit(limit).offset(offset)
        )
        return list(rows.scalars().all()), int(total or 0)

    async def list_eval_runs(self, organization_id: uuid.UUID, limit: int = 20) -> list[AIEvalRun]:
        rows = await self.session.execute(
            select(AIEvalRun)
            .where(AIEvalRun.organization_id == organization_id)
            .order_by(AIEvalRun.created_at.desc())
            .limit(limit)
        )
        return list(rows.scalars().all())

    async def get_eval_run(self, organization_id: uuid.UUID, run_id: uuid.UUID) -> AIEvalRun | None:
        result = await self.session.execute(
            select(AIEvalRun)
            .where(AIEvalRun.id == run_id, AIEvalRun.organization_id == organization_id)
            .options(selectinload(AIEvalRun.results))
        )
        return result.scalar_one_or_none()

    async def summary(self, organization_id: uuid.UUID, days: int = 7) -> dict:
        since = _now() - timedelta(days=days)
        interactions = list(
            (
                await self.session.execute(
                    select(AIInteraction)
                    .where(AIInteraction.organization_id == organization_id, AIInteraction.created_at >= since)
                    .order_by(AIInteraction.created_at.desc())
                    .limit(SUMMARY_ROW_CAP)
                )
            )
            .scalars()
            .all()
        )
        # Interaction calls only: evaluation runs are reported separately, so
        # they don't skew production latency and error rates.
        calls = list(
            (
                await self.session.execute(
                    select(AILLMCall)
                    .where(
                        AILLMCall.organization_id == organization_id,
                        AILLMCall.created_at >= since,
                        AILLMCall.interaction_id.is_not(None),
                    )
                    .limit(SUMMARY_ROW_CAP)
                )
            )
            .scalars()
            .all()
        )

        outcomes = Counter(i.outcome for i in interactions)
        answered = [i for i in interactions if i.outcome == "answered"]
        latencies = [i.total_latency_ms for i in answered]
        checked = [i for i in interactions if i.checks_passed is not None]
        grounded_scores = [i.groundedness_score for i in interactions if i.groundedness_score is not None]
        rated = [i for i in interactions if i.feedback_rating is not None]
        helpful = sum(1 for i in rated if i.feedback_rating == 1)

        by_purpose: dict[str, list[AILLMCall]] = defaultdict(list)
        for c in calls:
            by_purpose[c.purpose].append(c)

        daily: dict[str, dict] = {}
        for d in range(days - 1, -1, -1):
            key = (_now() - timedelta(days=d)).date().isoformat()
            daily[key] = {"date": key, "interactions": 0, "flagged": 0, "tokens": 0, "latencies": []}
        for i in interactions:
            created = i.created_at if i.created_at.tzinfo else i.created_at.replace(tzinfo=UTC)
            bucket = daily.get(created.date().isoformat())
            if bucket is None:
                continue
            bucket["interactions"] += 1
            bucket["flagged"] += 1 if i.checks_passed is False else 0
            bucket["tokens"] += i.total_tokens or 0
            if i.outcome == "answered":
                bucket["latencies"].append(i.total_latency_ms)
        daily_series = [
            {
                "date": b["date"],
                "interactions": b["interactions"],
                "flagged": b["flagged"],
                "tokens": b["tokens"],
                "p50_latency_ms": percentile(b["latencies"], 50),
            }
            for b in daily.values()
        ]

        def rate(part: int, whole: int) -> float | None:
            return None if whole == 0 else round(part / whole, 4)

        return {
            "window_days": days,
            "truncated": len(interactions) >= SUMMARY_ROW_CAP or len(calls) >= SUMMARY_ROW_CAP,
            "interactions": {
                "total": len(interactions),
                "by_kind": dict(Counter(i.kind for i in interactions)),
                "by_outcome": dict(outcomes),
                "answered_rate": rate(len(answered), len(interactions)),
            },
            "latency_ms": {"p50": percentile(latencies, 50), "p95": percentile(latencies, 95)},
            "quality": {
                "checked": len(checked),
                "checks_pass_rate": rate(sum(1 for i in checked if i.checks_passed), len(checked)),
                "flagged": sum(1 for i in checked if not i.checks_passed),
                "avg_groundedness": None
                if not grounded_scores
                else round(sum(grounded_scores) / len(grounded_scores), 4),
            },
            "feedback": {"rated": len(rated), "helpful": helpful, "not_helpful": len(rated) - helpful,
                         "helpful_rate": rate(helpful, len(rated))},
            "llm": {
                "calls": len(calls),
                "errors": sum(1 for c in calls if c.status == "error"),
                "error_rate": rate(sum(1 for c in calls if c.status == "error"), len(calls)),
                "prompt_tokens": sum(c.prompt_tokens or 0 for c in calls),
                "completion_tokens": sum(c.completion_tokens or 0 for c in calls),
                "models": dict(Counter(c.model for c in calls)),
                "by_purpose": [
                    {
                        "purpose": purpose,
                        "calls": len(items),
                        "errors": sum(1 for c in items if c.status == "error"),
                        "p50_latency_ms": percentile([c.latency_ms for c in items], 50),
                        "p95_latency_ms": percentile([c.latency_ms for c in items], 95),
                        "total_tokens": sum(c.total_tokens or 0 for c in items),
                    }
                    for purpose, items in sorted(by_purpose.items())
                ],
            },
            "daily": daily_series,
        }
