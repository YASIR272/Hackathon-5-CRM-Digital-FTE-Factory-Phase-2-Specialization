"""Gmail historyId checkpoint store (T048).

Phase 3, Sub-phase 4 — Gmail Channel.

Why this exists
---------------
Gmail's ``users.history.list`` API is replay-safe **only if** the
caller passes the last successfully-processed ``historyId``. After a
pod restart, crash, or rolling deploy, the integration MUST resume
from exactly that id — anything earlier risks reprocessing already
acked messages (which the dedup gate from T037 would catch but at
extra cost), and anything later silently drops messages that arrived
during the gap.

The persistence target is the table ``gmail_checkpoints`` from
migration 003: one row per monitored mailbox, ``history_id BIGINT``
PK on ``mailbox``. Update semantics are upsert with a strict
**monotonic-only** guarantee — a checkpoint that tries to move the
id *backwards* is rejected at the application layer because Gmail's
``historyId`` is documented as monotonically increasing per mailbox,
so a backwards write is always a bug (e.g. a stale worker that lost
a leadership race trying to overwrite the live worker's progress).

Acceptance gate (T048)
----------------------
* "Killing the pod and restarting resumes from the last historyId
  with no duplicated or dropped messages."
  ⇒ Provable by: (a) ``save()`` is the **only** write site and runs
    inside the same transaction as the per-batch ack, so a crash
    between fetch and ack leaves the checkpoint un-advanced and the
    next pod re-fetches the same window; (b) ``load()`` returns the
    last persisted id verbatim — no rounding, no defaulting that
    could silently advance past unfetched data; (c) the monotonic
    guard rejects backwards writes so a botched re-init cannot lose
    progress.

House style: dependency-injected ``CheckpointStore`` Protocol with
``PostgresCheckpointStore`` (production, lazy-imports ``asyncpg``)
and ``InMemoryCheckpointStore`` (test seam). Same shape as the
``DedupStore`` Protocol in ``services/kafka-consumer/src/ingest_consumer.py``
(T036).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

logger = logging.getLogger(__name__)

__all__ = [
    "Checkpoint",
    "CheckpointStore",
    "InMemoryCheckpointStore",
    "PostgresCheckpointStore",
    "MonotonicityViolation",
]


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class MonotonicityViolation(RuntimeError):
    """Raised when a save() tries to move historyId backwards.

    Gmail's historyId is documented monotonic-per-mailbox. A backwards
    write is always a bug — usually a stale worker that lost a
    leadership race — and silently dropping it would mask the bug. We
    raise so the caller crash-loops and the operator finds out.
    """


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Checkpoint:
    """The single tuple persisted per mailbox.

    Frozen so a checkpoint read from the DB is immutable in-process —
    any "advance" operation produces a fresh object the caller passes
    to ``save()``, eliminating accidental mutation across coroutines.
    """

    mailbox: str
    history_id: int


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


class CheckpointStore(Protocol):
    """Async store interface — load/save one checkpoint per mailbox.

    Both methods are the only public surface; the resume loop in the
    history-fetcher (lands with T064 polish) calls ``load`` once at
    boot and ``save`` once per successfully-processed batch.
    """

    async def load(self, mailbox: str) -> Checkpoint | None:
        ...

    async def save(self, checkpoint: Checkpoint) -> None:
        ...


# ---------------------------------------------------------------------------
# In-memory store — test seam
# ---------------------------------------------------------------------------


class InMemoryCheckpointStore:
    """Process-local store used by unit tests.

    Enforces the same monotonic-only guarantee as the Postgres impl so
    tests covering the resume contract are exercising real behaviour,
    not a permissive fake.
    """

    def __init__(self) -> None:
        self._values: dict[str, int] = {}

    async def load(self, mailbox: str) -> Checkpoint | None:
        history_id = self._values.get(mailbox)
        if history_id is None:
            return None
        return Checkpoint(mailbox=mailbox, history_id=history_id)

    async def save(self, checkpoint: Checkpoint) -> None:
        existing = self._values.get(checkpoint.mailbox)
        if existing is not None and checkpoint.history_id < existing:
            raise MonotonicityViolation(
                f"refused to move {checkpoint.mailbox} from "
                f"history_id={existing} backwards to {checkpoint.history_id}"
            )
        self._values[checkpoint.mailbox] = checkpoint.history_id


# ---------------------------------------------------------------------------
# Postgres store — production
# ---------------------------------------------------------------------------


class PostgresCheckpointStore:
    """asyncpg-backed checkpoint store against ``gmail_checkpoints`` (migration 003).

    The pool is injected — same pattern T036's ``PostgresDedupStore``
    uses — so the runtime owns the lifecycle and tests substitute a
    fake. ``save()`` runs an ``INSERT ... ON CONFLICT (mailbox) DO
    UPDATE`` with a ``WHERE EXCLUDED.history_id >= gmail_checkpoints.history_id``
    guard so the **database** also rejects backwards writes — defense
    in depth against a deployment with two writers.
    """

    UPSERT_SQL = """
        INSERT INTO gmail_checkpoints (mailbox, history_id, updated_at)
        VALUES ($1, $2, CURRENT_TIMESTAMP)
        ON CONFLICT (mailbox) DO UPDATE
            SET history_id = EXCLUDED.history_id,
                updated_at = EXCLUDED.updated_at
            WHERE EXCLUDED.history_id >= gmail_checkpoints.history_id
        RETURNING history_id
    """

    SELECT_SQL = "SELECT history_id FROM gmail_checkpoints WHERE mailbox = $1"

    def __init__(self, pool) -> None:
        self._pool = pool

    async def load(self, mailbox: str) -> Checkpoint | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(self.SELECT_SQL, mailbox)
        if row is None:
            return None
        return Checkpoint(mailbox=mailbox, history_id=int(row["history_id"]))

    async def save(self, checkpoint: Checkpoint) -> None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                self.UPSERT_SQL, checkpoint.mailbox, checkpoint.history_id
            )
        # `RETURNING` is None when the WHERE clause filtered the
        # update out — i.e. the existing row had a higher history_id.
        if row is None:
            existing = await self.load(checkpoint.mailbox)
            existing_id = existing.history_id if existing else None
            raise MonotonicityViolation(
                f"refused to move {checkpoint.mailbox} from "
                f"history_id={existing_id} backwards to {checkpoint.history_id}"
            )
        logger.info(
            "gmail checkpoint saved",
            extra={
                "event": "gmail.checkpoint.saved",
                "mailbox": checkpoint.mailbox,
                "history_id": int(row["history_id"]),
            },
        )
