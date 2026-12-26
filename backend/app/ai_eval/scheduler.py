"""Runs due evaluation schedules on an interval, inside the API process (like
the alert, retention and report schedulers)."""

import asyncio
import logging

from app.services.ai_eval_schedule_service import EvalScheduleService

logger = logging.getLogger("nexus.ai_eval_schedules")


class EvalScheduler:
    def __init__(self, interval_seconds: int):
        self.interval = interval_seconds
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        from app.core.database import AsyncSessionLocal

        if self.interval <= 0 or AsyncSessionLocal is None:
            return
        self._task = asyncio.create_task(self._run(), name="ai-eval-scheduler")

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
                    summary = await EvalScheduleService(session).run_due()
                if summary["due"]:
                    logger.info("Scheduled evaluations: %s", summary)
            except Exception:  # noqa: BLE001 - keep the loop alive
                logger.exception("Scheduled evaluations pass failed")
