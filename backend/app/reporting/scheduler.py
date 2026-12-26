"""Runs due report schedules on an interval, inside the API process (like the
alert and retention schedulers). Each schedule is claimed before it runs, so
several workers don't generate the same report twice."""

import asyncio
import logging

from app.services.report_schedule_service import ReportScheduleService

logger = logging.getLogger("nexus.report_schedules")


class ReportScheduler:
    def __init__(self, interval_seconds: int):
        self.interval = interval_seconds
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        from app.core.database import AsyncSessionLocal

        if self.interval <= 0 or AsyncSessionLocal is None:
            return
        self._task = asyncio.create_task(self._run(), name="report-scheduler")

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
                    summary = await ReportScheduleService(session).run_due()
                if summary["due"]:
                    logger.info("Scheduled reports: %s", summary)
            except Exception:  # noqa: BLE001 - keep the loop alive
                logger.exception("Scheduled reports pass failed")
