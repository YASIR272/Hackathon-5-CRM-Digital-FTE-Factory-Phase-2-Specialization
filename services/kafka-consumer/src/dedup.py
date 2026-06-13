"""Dedup helper (T037).

Single arbitration point for the "exactly one ticket per `message_id`"
invariant. The primitive is a Postgres `INSERT … ON CONFLICT DO NOTHING`
against `processed_messages` (migration 002). The PRIMARY KEY on
`message_id` does the heavy lifting: under concurrent inserts of the
same id, the database serialises and only one inserter wins; everyone
else gets `None` from `RETURNING`.

This helper extracts that primitive out of `ingest_consumer.py` (T036)
so every consumer in the codebase — ingest, response (T038), and the
DLQ replayer (T039) — uses one source of truth.

Three responsibilities:

1. ``claim()`` — first-write wins. Returns True iff this caller wrote
   the row; False if the row already existed.
2. ``has_processed()`` — read-only check. Useful before doing
   expensive side-effects when the caller doesn't want to write a
   claim row themselves (e.g. a DLQ replayer asking "did the original
   ingest handler already finish?").
3. ``sweep_expired()`` — TTL maintenance. Deletes rows older than
   ``retention_days`` (default 30, matching the spec). Designed to
   run as a CronJob; idempotent and chunked so it never holds a long
   transaction against the live table.

The TTL window is generous on purpose. Kafka redeliveries on a given
record happen on the order of seconds-to-minutes, not weeks. 30 days
gives us margin against operator-driven topic re-seeks during incident
response without bloating the table indefinitely.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional, Protocol

logger = logging.getLogger(__name__)

DEFAULT_RETENTION_DAYS = 30
DEFAULT_SWEEP_BATCH_SIZE = 1000

VALID_CHANNELS = frozenset({"email", "whatsapp", "webform"})


class DedupHelper(Protocol):
    """Public interface every consumer codes against."""

    async def claim(
        self,
        message_id: uuid.UUID,
        channel: str,
        correlation_id: uuid.UUID,
    ) -> bool:
        ...

    async def has_processed(self, message_id: uuid.UUID) -> bool:
        ...

    async def sweep_expired(
        self,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        batch_size: int = DEFAULT_SWEEP_BATCH_SIZE,
    ) -> int:
        ...


class PostgresDedupHelper:
    """asyncpg-backed implementation of :class:`DedupHelper`.

    The pool is injected so the helper can be shared between the
    request-path API process (which already owns a pool via
    ``services/api/database.py``) and the long-lived Kafka consumer
    processes (which build their own pool in ``main()``).
    """

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def claim(
        self,
        message_id: uuid.UUID,
        channel: str,
        correlation_id: uuid.UUID,
    ) -> bool:
        """Return True iff this call inserted the row.

        Caller MUST treat False as "another worker already processed
        this message; do not re-run side-effects." The CHECK constraint
        on ``processed_messages.channel`` is enforced server-side so a
        bad channel here surfaces as an asyncpg ``CheckViolationError``
        rather than silently failing the dedup gate.
        """

        if channel not in VALID_CHANNELS:
            raise ValueError(
                f"channel must be one of {sorted(VALID_CHANNELS)}; got {channel!r}"
            )

        sql = (
            "INSERT INTO processed_messages "
            "(message_id, channel, correlation_id) "
            "VALUES ($1, $2, $3) "
            "ON CONFLICT (message_id) DO NOTHING "
            "RETURNING message_id"
        )
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(sql, message_id, channel, correlation_id)
        first = row is not None
        logger.debug(
            "dedup.claim message_id=%s channel=%s first=%s",
            message_id,
            channel,
            first,
        )
        return first

    async def has_processed(self, message_id: uuid.UUID) -> bool:
        sql = "SELECT 1 FROM processed_messages WHERE message_id = $1"
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(sql, message_id)
        return row is not None

    async def sweep_expired(
        self,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        batch_size: int = DEFAULT_SWEEP_BATCH_SIZE,
    ) -> int:
        """Delete rows older than ``retention_days``. Returns rows removed.

        Chunked so a backlog of months of rows doesn't blow up the
        WAL or block writers. Each batch runs as its own short
        transaction. Safe to run on the same schedule as the
        ``pii_access_log`` retention sweep (T009 territory).
        """

        if retention_days < 1:
            raise ValueError("retention_days must be >= 1")
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")

        sql = (
            "WITH expired AS ("
            "  SELECT message_id FROM processed_messages "
            "  WHERE first_seen_at < NOW() - ($1::int || ' days')::interval "
            "  ORDER BY first_seen_at "
            "  LIMIT $2 "
            "  FOR UPDATE SKIP LOCKED"
            ") "
            "DELETE FROM processed_messages p "
            "USING expired e WHERE p.message_id = e.message_id "
            "RETURNING p.message_id"
        )

        total = 0
        async with self._pool.acquire() as conn:
            while True:
                rows = await conn.fetch(sql, retention_days, batch_size)
                if not rows:
                    break
                total += len(rows)
                logger.info(
                    "dedup.sweep deleted %d rows (cumulative %d)", len(rows), total
                )
                if len(rows) < batch_size:
                    break
        return total


class InMemoryDedupHelper:
    """Test seam — same Protocol shape, no Postgres required.

    Used by the consumer unit tests (T036, T038) and by the concurrent-
    insert stress test below. Thread-safe via an :mod:`asyncio` lock so
    a hostile concurrent test still observes single-winner semantics.
    """

    def __init__(self) -> None:
        import asyncio

        self._seen: dict[uuid.UUID, tuple[str, uuid.UUID]] = {}
        self._lock = asyncio.Lock()

    async def claim(
        self,
        message_id: uuid.UUID,
        channel: str,
        correlation_id: uuid.UUID,
    ) -> bool:
        if channel not in VALID_CHANNELS:
            raise ValueError(f"channel must be one of {sorted(VALID_CHANNELS)}")
        async with self._lock:
            if message_id in self._seen:
                return False
            self._seen[message_id] = (channel, correlation_id)
            return True

    async def has_processed(self, message_id: uuid.UUID) -> bool:
        return message_id in self._seen

    async def sweep_expired(
        self,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        batch_size: int = DEFAULT_SWEEP_BATCH_SIZE,
    ) -> int:
        # No timestamp tracking in the in-memory variant — sweep is a
        # no-op. The Postgres helper is the production code path.
        return 0


__all__ = [
    "DedupHelper",
    "PostgresDedupHelper",
    "InMemoryDedupHelper",
    "DEFAULT_RETENTION_DAYS",
    "DEFAULT_SWEEP_BATCH_SIZE",
    "VALID_CHANNELS",
]
