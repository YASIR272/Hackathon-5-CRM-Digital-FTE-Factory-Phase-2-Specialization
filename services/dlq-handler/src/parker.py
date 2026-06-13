"""DLQ parker + depth alerter (T039).

Two related responsibilities live here so the replayer (``replayer.py``)
has one cohesive collaborator:

1. ``Parker`` — durable sink for records the replayer will not retry
   (permanent failures, exhausted transients, malformed DLQ envelopes).
   Parked records land in the ``dlq_parked_messages`` table so a human
   operator can inspect, fix, and either replay manually or delete.

2. ``DepthAlerter`` — periodic sampler that emits an alert when any DLQ
   topic stays at depth > 0 for longer than the configured window
   (spec: 5 minutes). The alerter is intentionally a *push* surface
   (it calls ``Notifier.notify(...)``) rather than scraping Prometheus
   directly, so the production wiring can route to PagerDuty/Slack/
   webhook with no code changes here.

Both components are dependency-injected via Protocols so the unit
tests in ``services/dlq-handler/tests/`` run without Postgres or
Kafka.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Optional, Protocol

logger = logging.getLogger(__name__)

DEFAULT_DEPTH_ALERT_WINDOW_SECONDS = 300  # 5 minutes per spec
DEFAULT_POLL_INTERVAL_SECONDS = 30


# ---------------------------------------------------------------------------
# Parker
# ---------------------------------------------------------------------------


@dataclass
class ParkedRecord:
    """In-memory mirror of a row in ``dlq_parked_messages``."""

    correlation_id: uuid.UUID
    original_topic: str
    error_kind: str
    error_reason: str
    error_message: str
    attempt: int
    park_reason: str
    raw_value_b64: str


class ParkStore(Protocol):
    async def insert(self, record: ParkedRecord) -> None:
        ...


class InMemoryParkStore:
    """Test seam — same Protocol shape, no Postgres required."""

    def __init__(self) -> None:
        self.records: list[ParkedRecord] = []

    async def insert(self, record: ParkedRecord) -> None:
        self.records.append(record)


class PostgresParkStore:
    """asyncpg-backed park store.

    The ``dlq_parked_messages`` table is intentionally NOT a migration
    in this PR — its schema lands with the M2 polish migration (T044
    runbook update references it). For now the SQL is inlined so the
    integration test against a Testcontainers Postgres can stand the
    table up via ``CREATE TABLE IF NOT EXISTS``.
    """

    DDL = (
        "CREATE TABLE IF NOT EXISTS dlq_parked_messages ("
        " id UUID PRIMARY KEY DEFAULT gen_random_uuid(),"
        " correlation_id UUID NOT NULL,"
        " original_topic TEXT NOT NULL,"
        " error_kind TEXT NOT NULL,"
        " error_reason TEXT NOT NULL,"
        " error_message TEXT,"
        " attempt INT NOT NULL,"
        " park_reason TEXT NOT NULL,"
        " raw_value_b64 TEXT NOT NULL,"
        " parked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()"
        ")"
    )

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def insert(self, record: ParkedRecord) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO dlq_parked_messages "
                "(correlation_id, original_topic, error_kind, error_reason, "
                " error_message, attempt, park_reason, raw_value_b64) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
                record.correlation_id,
                record.original_topic,
                record.error_kind,
                record.error_reason,
                record.error_message,
                record.attempt,
                record.park_reason,
                record.raw_value_b64,
            )


class Parker:
    """Routes a replayer-rejected record into the park store + audit log.

    Public surface matches ``replayer.ParkerLike`` so the replayer can
    swap fakes seamlessly in tests.
    """

    def __init__(self, store: ParkStore) -> None:
        self._store = store

    async def park(self, envelope: Any, *, reason: str) -> None:
        # ``envelope`` is the DLQEnvelope dataclass from replayer.py.
        # Imported lazily inside park() rather than at module import to
        # keep parker.py independently importable (e.g. by the depth
        # alerter, which has no replayer coupling).
        record = ParkedRecord(
            correlation_id=envelope.correlation_id,
            original_topic=envelope.original_topic,
            error_kind=envelope.error_kind,
            error_reason=envelope.error_reason,
            error_message=envelope.error_message,
            attempt=envelope.attempt,
            park_reason=reason,
            raw_value_b64=envelope.original_value_b64,
        )
        await self._store.insert(record)
        logger.warning(
            "dlq.park correlation_id=%s topic=%s reason=%s attempt=%s",
            record.correlation_id,
            record.original_topic,
            reason,
            record.attempt,
        )


# ---------------------------------------------------------------------------
# Depth alerter
# ---------------------------------------------------------------------------


class DepthSampler(Protocol):
    async def sample(self) -> Mapping[str, int]:
        """Return current message depth per DLQ topic."""


class Notifier(Protocol):
    async def notify(self, *, topic: str, depth: int, since_seconds: float) -> None:
        ...


class _MonotonicClock:
    def __call__(self) -> float:
        return time.monotonic()


@dataclass
class _TopicState:
    first_nonzero_at: Optional[float] = None
    last_alerted_at: Optional[float] = None


class DepthAlerter:
    """Stateful alerter — fires when a topic stays non-empty for >= window.

    Behaviour:

    * On first observation of depth > 0 for a topic, record the timestamp.
    * On every subsequent sample, if depth stayed > 0 the entire time and
      the elapsed window has crossed ``window_seconds``, call
      ``Notifier.notify`` and remember the alert time so we don't spam.
    * If depth drops to 0, reset state for that topic — the next non-zero
      sample starts a fresh window.

    Re-alert cadence: at most one notification per topic per window.
    """

    def __init__(
        self,
        *,
        sampler: DepthSampler,
        notifier: Notifier,
        window_seconds: float = DEFAULT_DEPTH_ALERT_WINDOW_SECONDS,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._sampler = sampler
        self._notifier = notifier
        self._window = float(window_seconds)
        self._poll_interval = float(poll_interval_seconds)
        self._clock = clock or _MonotonicClock()
        self._state: dict[str, _TopicState] = {}

    async def tick(self) -> list[tuple[str, int, float]]:
        """Run one observation cycle. Returns alerts fired this tick.

        Exposed as a public coroutine so tests can drive the alerter
        deterministically with a mock clock instead of waiting wall-clock
        time. The production loop in ``run_alerter`` calls this on a
        timer.
        """

        depths = await self._sampler.sample()
        now = self._clock()
        fired: list[tuple[str, int, float]] = []
        seen_topics = set(depths.keys())

        for topic, depth in depths.items():
            state = self._state.setdefault(topic, _TopicState())
            if depth <= 0:
                state.first_nonzero_at = None
                state.last_alerted_at = None
                continue
            if state.first_nonzero_at is None:
                state.first_nonzero_at = now
                continue
            elapsed = now - state.first_nonzero_at
            if elapsed < self._window:
                continue
            if (
                state.last_alerted_at is not None
                and (now - state.last_alerted_at) < self._window
            ):
                continue
            await self._notifier.notify(
                topic=topic,
                depth=depth,
                since_seconds=elapsed,
            )
            state.last_alerted_at = now
            fired.append((topic, depth, elapsed))

        # Tidy up state for topics that disappeared from the sample.
        for stale in [t for t in self._state if t not in seen_topics]:
            self._state.pop(stale, None)
        return fired

    async def run(self, stop_event: asyncio.Event) -> None:  # pragma: no cover
        while not stop_event.is_set():
            try:
                await self.tick()
            except Exception:
                logger.exception("depth alerter tick failed")
            try:
                await asyncio.wait_for(
                    stop_event.wait(), timeout=self._poll_interval
                )
            except asyncio.TimeoutError:
                continue


__all__ = [
    "DEFAULT_DEPTH_ALERT_WINDOW_SECONDS",
    "DEFAULT_POLL_INTERVAL_SECONDS",
    "ParkedRecord",
    "ParkStore",
    "InMemoryParkStore",
    "PostgresParkStore",
    "Parker",
    "DepthSampler",
    "Notifier",
    "DepthAlerter",
]
