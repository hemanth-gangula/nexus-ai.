"""Workspace activity for the dashboard Overview.

Counts AI requests, tokens, success rate and uploads in the selected window
and in the window before it (for "vs previous" changes), buckets them over
time for the charts, and lists the latest AI requests.

The recent list carries no question or answer text: any member can open the
Overview, and other members' questions stay with the admin-only AI
observability pages.
"""

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_observability import AIInteraction
from app.models.dataset import Dataset
from app.models.document import RagDocument

KINDS = ("nl_sql", "agents", "rag")
RECENT_LIMIT = 8
# Bounds the rows read per window for a very busy organization.
ROW_CAP = 20_000


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _metric(current: float | None, previous: float | None) -> dict:
    return {"current": current, "previous": previous}


def _success_rate(interactions: list[AIInteraction]) -> float | None:
    if not interactions:
        return None
    return round(100 * sum(1 for i in interactions if i.outcome == "answered") / len(interactions), 1)


class OverviewService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _rows(self, model, organization_id: uuid.UUID, since: datetime, until: datetime) -> list:
        result = await self.session.execute(
            select(model)
            .where(model.organization_id == organization_id, model.created_at >= since, model.created_at < until)
            .order_by(model.created_at.desc())
            .limit(ROW_CAP)
        )
        return list(result.scalars().all())

    async def activity(self, organization_id: uuid.UUID, days: int, user_id: uuid.UUID | None = None) -> dict:
        now = _now()
        start = now - timedelta(days=days)
        previous_start = start - timedelta(days=days)
        # Hourly buckets for a one-day window, daily otherwise.
        step = timedelta(hours=1) if days == 1 else timedelta(days=1)

        current_ai = await self._rows(AIInteraction, organization_id, start, now + timedelta(seconds=1))
        previous_ai = await self._rows(AIInteraction, organization_id, previous_start, start)
        current_uploads = [
            *await self._rows(Dataset, organization_id, start, now + timedelta(seconds=1)),
            *await self._rows(RagDocument, organization_id, start, now + timedelta(seconds=1)),
        ]
        previous_uploads = [
            *await self._rows(Dataset, organization_id, previous_start, start),
            *await self._rows(RagDocument, organization_id, previous_start, start),
        ]

        def tokens(rows: list[AIInteraction]) -> int:
            return sum(i.total_tokens or 0 for i in rows)

        buckets: list[dict] = []
        if days == 1:
            first = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
        else:
            first = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
        for n in range(24 if days == 1 else days):
            begin = first + n * step
            buckets.append(
                {"start": begin.isoformat(), **{k: 0 for k in KINDS}, "tokens": 0, "answered": 0, "uploads": 0}
            )

        def bucket_for(created: datetime) -> dict | None:
            index = int((_aware(created) - first) // step)
            return buckets[index] if 0 <= index < len(buckets) else None

        for i in current_ai:
            bucket = bucket_for(i.created_at)
            if bucket is None:
                continue
            if i.kind in KINDS:
                bucket[i.kind] += 1
            bucket["tokens"] += i.total_tokens or 0
            bucket["answered"] += 1 if i.outcome == "answered" else 0
        for row in current_uploads:
            bucket = bucket_for(row.created_at)
            if bucket is not None:
                bucket["uploads"] += 1

        dataset_ids = {i.dataset_id for i in current_ai[:RECENT_LIMIT] if i.dataset_id}
        names: dict[uuid.UUID, str] = {}
        if dataset_ids:
            result = await self.session.execute(select(Dataset.id, Dataset.name).where(Dataset.id.in_(dataset_ids)))
            names = {row.id: row.name for row in result}

        return {
            "days": days,
            "bucket": "hour" if days == 1 else "day",
            "metrics": {
                "ai_requests": _metric(len(current_ai), len(previous_ai)),
                "success_rate": _metric(_success_rate(current_ai), _success_rate(previous_ai)),
                "tokens": _metric(tokens(current_ai), tokens(previous_ai)),
                "uploads": _metric(len(current_uploads), len(previous_uploads)),
            },
            "by_kind": {k: Counter(i.kind for i in current_ai).get(k, 0) for k in KINDS},
            "series": buckets,
            "recent": [
                {
                    "id": str(i.id),
                    "created_at": _aware(i.created_at).isoformat(),
                    "kind": i.kind,
                    "outcome": i.outcome,
                    "latency_ms": i.total_latency_ms,
                    "total_tokens": i.total_tokens,
                    "dataset_name": names.get(i.dataset_id) if i.dataset_id else None,
                    "mine": user_id is not None and i.user_id == user_id,
                }
                for i in current_ai[:RECENT_LIMIT]
            ],
        }
