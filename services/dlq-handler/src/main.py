"""DLQ handler service — Phase 3 skeleton with async lifecycle.

Placeholder entry point. Full replay/parking logic is implemented in tasks.md T039
(`services/dlq-handler/src/replayer.py` + `parker.py`). This module only exposes a
safe async lifecycle surface so that deployment manifests, health probes, and tests
have something to target ahead of the full implementation.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from types import FrameType

logger = logging.getLogger("dlq_handler")


class DLQHandler:
    """Minimal async lifecycle placeholder for the DLQ handler service.

    Safe to call ``stop()`` before ``start()`` or twice in a row — both are no-ops.
    """

    def __init__(self) -> None:
        self._running: bool = False
        self._stopped_event: asyncio.Event = asyncio.Event()
        self._stopped_event.set()

    async def start(self) -> None:
        """Run the service until ``stop()`` is called.

        Idempotent: calling twice concurrently is a no-op on the second call.
        Keeps the event loop alive via a non-busy ``asyncio.sleep`` tick so pods
        stay healthy and future Kafka consumer work (T039) has a live loop to
        attach to. CPU cost at idle is effectively zero — the sleep yields to
        the loop scheduler rather than spinning.
        """
        if self._running:
            logger.warning("DLQHandler.start() called but handler is already running")
            return
        self._running = True
        self._stopped_event.clear()
        logger.info("DLQHandler started")
        try:
            # Kafka consumer wiring lands in T039. For now, idle until stop().
            while self._running:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            logger.info("DLQHandler.start() cancelled")
            raise
        finally:
            logger.debug("DLQHandler.start() loop exited")

    async def stop(self) -> None:
        """Stop consuming and release resources. Idempotent and crash-safe."""
        if not self._running:
            logger.info("DLQHandler.stop() called but handler was not running")
            self._stopped_event.set()
            return
        self._running = False
        try:
            # Full shutdown (flush offsets, close consumer) lands in T039.
            logger.info("DLQHandler stopping")
        except Exception:  # pragma: no cover - defensive, shouldn't happen in skeleton
            logger.exception("DLQHandler.stop() encountered an error during shutdown")
        finally:
            self._stopped_event.set()
            logger.info("DLQHandler stopped")

    async def wait_until_stopped(self) -> None:
        """Block until ``stop()`` has completed."""
        await self._stopped_event.wait()

    @property
    def is_running(self) -> bool:
        return self._running


async def _run() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    handler = DLQHandler()
    loop = asyncio.get_running_loop()
    stop_signal = asyncio.Event()

    def _request_stop(signum: int, _frame: FrameType | None = None) -> None:
        logger.info("Received signal %s, requesting shutdown", signum)
        loop.call_soon_threadsafe(stop_signal.set)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_stop, sig)
        except NotImplementedError:
            # Windows: add_signal_handler unsupported; fall back to signal.signal.
            signal.signal(sig, _request_stop)

    run_task = asyncio.create_task(handler.start(), name="dlq-handler.start")
    try:
        await stop_signal.wait()
    finally:
        await handler.stop()
        await run_task


if __name__ == "__main__":
    asyncio.run(_run())
