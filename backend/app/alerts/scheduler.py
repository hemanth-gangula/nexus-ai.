"""Evaluates every active alert rule on a fixed interval, inside the API process.

One loop per process. With several API workers each runs its own loop; the
"skip if an unacknowledged event already exists" rule keeps that from
creating duplicate alerts beyond a rare race.
"""

import asyncio
import logging
import uuid

import pandas as pd
from sqlalchemy import select

from app.alerts.evaluator import AlertEvaluationError
from app.email.sender import get_email_sender
from app.models.alert import AlertRule
from app.models.dataset import Dataset
from app.services.alert_service import AlertService

logger = logging.getLogger("nexus.alerts")


def read_dataset_frame(dataset: Dataset) -> pd.DataFrame:
    if dataset.source_type.value == "csv":
        return pd.read_csv(dataset.storage_path)
    return pd.read_excel(dataset.storage_path)


async def evaluate_active_rules(session) -> dict:
    """One pass over every active rule. Returns counts, for logs and tests."""
    summary = {"checked": 0, "triggered": 0, "new_events": 0, "failed": 0}
    rules = (await session.execute(select(AlertRule).where(AlertRule.is_active.is_(True)))).scalars().all()
    frames: dict[uuid.UUID, pd.DataFrame] = {}
    service = AlertService(session, email_sender=get_email_sender())
    for rule in rules:
        summary["checked"] += 1
        try:
            if rule.dataset_id not in frames:
                dataset = await session.get(Dataset, rule.dataset_id)
                if dataset is None:
                    raise AlertEvaluationError("dataset no longer exists")
                frames[rule.dataset_id] = await asyncio.to_thread(read_dataset_frame, dataset)
            triggered, _, _, event = await service.evaluate_rule(rule, frames[rule.dataset_id], skip_if_open=True)
        except Exception as exc:  # noqa: BLE001 - one broken rule must not stop the others
            summary["failed"] += 1
            logger.warning("Alert rule %s could not be evaluated: %s", rule.id, exc)
            await session.rollback()
            continue
        summary["triggered"] += int(triggered)
        summary["new_events"] += int(event is not None)
    return summary


class AlertScheduler:
    def __init__(self, interval_seconds: int):
        self.interval = interval_seconds
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        from app.core.database import AsyncSessionLocal

        if self.interval <= 0 or AsyncSessionLocal is None:
            return
        self._task = asyncio.create_task(self._run(), name="alert-scheduler")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _run(self) -> None:
        from app.core.database import AsyncSessionLocal

        while True:
            await asyncio.sleep(self.interval)
            try:
                async with AsyncSessionLocal() as session:
                    summary = await evaluate_active_rules(session)
                if summary["checked"]:
                    logger.info("Scheduled alert check: %s", summary)
            except Exception:  # noqa: BLE001 - keep the loop alive
                logger.exception("Scheduled alert check failed")
