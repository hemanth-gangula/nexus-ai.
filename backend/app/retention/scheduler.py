"""Applies every organization's AI retention policy on an interval, inside
the API process (like the alert scheduler). Purging is idempotent, so
several workers running it at once only repeat work."""

import asyncio
import logging

from app.retention.purge import purge_all

logger = logging.getLogger("nexus.retention")


class RetentionScheduler:
    def __init__(self, interval_seconds: int):
        self.interval = interval_seconds
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        from app.core.database import AsyncSessionLocal

        if self.interval <= 0 or AsyncSessionLocal is None:
            return
        self._task = asyncio.create_task(self._run(), name="retention-scheduler")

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
                    results = await purge_all(session)
                removed = {str(org): c for org, c in results.items() if any(c.values())}
                if removed:
                    logger.info("AI retention purge: %s", removed)
            except Exception:  # noqa: BLE001 - keep the loop alive
                logger.exception("AI retention purge failed")
