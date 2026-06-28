import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger(__name__)


class BackgroundTasks:
    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {
            "deals": asyncio.Lock(),
            "scan": asyncio.Lock(),
            "collect": asyncio.Lock(),
            "auctions": asyncio.Lock(),
        }
        self._running: dict[str, bool] = {}

    def is_running(self, name: str) -> bool:
        return self._running.get(name, False)

    async def run_exclusive(
        self,
        name: str,
        coro_factory: Callable[[], Awaitable[Any]],
        *,
        busy_message: str,
        on_busy: Callable[[], Awaitable[None]] | None = None,
    ) -> bool:
        lock = self._locks[name]
        if lock.locked() or self._running.get(name):
            if on_busy:
                await on_busy()
            return False

        async with lock:
            self._running[name] = True
            try:
                await coro_factory()
            finally:
                self._running[name] = False
        return True

    def spawn(self, name: str, coro: Awaitable[Any]) -> asyncio.Task:
        async def _wrapper() -> None:
            lock = self._locks[name]
            if lock.locked():
                logger.info("Skip spawn %s: already running", name)
                return
            async with lock:
                self._running[name] = True
                try:
                    await coro
                except Exception:
                    logger.exception("Background task %s failed", name)
                finally:
                    self._running[name] = False

        return asyncio.create_task(_wrapper(), name=f"bg-{name}")
