import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from src.database import SessionLocal
from src.maintenance.retention import run_daily

logger = logging.getLogger(__name__)

DAY_SECONDS = 24 * 60 * 60


async def _run_once() -> None:
    async with SessionLocal() as db:
        await run_daily(db, datetime.now(timezone.utc))


def start_scheduler(
    interval_seconds: float = DAY_SECONDS, run: Callable[[], Awaitable[None]] = _run_once
) -> asyncio.Task:
    """Run `run` now and then every interval; failures are logged, never raised."""

    async def loop() -> None:
        while True:
            try:
                await run()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("retention run failed")
            await asyncio.sleep(interval_seconds)

    return asyncio.create_task(loop(), name="retention-scheduler")


async def stop_scheduler(task: asyncio.Task) -> None:
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
