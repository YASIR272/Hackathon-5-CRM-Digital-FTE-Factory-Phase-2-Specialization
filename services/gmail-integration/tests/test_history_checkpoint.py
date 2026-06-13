"""Unit tests for `services.gmail_integration.history_checkpoint` (T048)."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parent.parent / "src" / "history_checkpoint.py"
spec = importlib.util.spec_from_file_location("history_checkpoint", _SRC)
assert spec and spec.loader
hc = importlib.util.module_from_spec(spec)
sys.modules["history_checkpoint"] = hc
spec.loader.exec_module(hc)


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro) if False else asyncio.run(coro)


# ---------------------------------------------------------------------------
# InMemoryCheckpointStore — round-trip + monotonic guard
# ---------------------------------------------------------------------------


def test_load_returns_none_when_absent():
    store = hc.InMemoryCheckpointStore()
    assert _run(store.load("support@example.com")) is None


def test_save_then_load_round_trips():
    store = hc.InMemoryCheckpointStore()
    cp = hc.Checkpoint(mailbox="support@example.com", history_id=42)
    _run(store.save(cp))

    loaded = _run(store.load("support@example.com"))
    assert loaded == cp
    assert loaded.history_id == 42


def test_save_advances_history_id():
    store = hc.InMemoryCheckpointStore()
    _run(store.save(hc.Checkpoint("m@x", 10)))
    _run(store.save(hc.Checkpoint("m@x", 11)))
    _run(store.save(hc.Checkpoint("m@x", 100)))

    cp = _run(store.load("m@x"))
    assert cp.history_id == 100


def test_save_allows_equal_history_id():
    """Replays of the same id (e.g. an idempotent retry of the same
    batch ack) must not raise — monotonic *non-decreasing*, not
    strictly increasing."""

    store = hc.InMemoryCheckpointStore()
    _run(store.save(hc.Checkpoint("m@x", 50)))
    _run(store.save(hc.Checkpoint("m@x", 50)))  # no raise
    cp = _run(store.load("m@x"))
    assert cp.history_id == 50


def test_save_rejects_backwards_write():
    store = hc.InMemoryCheckpointStore()
    _run(store.save(hc.Checkpoint("m@x", 100)))
    with pytest.raises(hc.MonotonicityViolation, match="backwards"):
        _run(store.save(hc.Checkpoint("m@x", 99)))

    # State unchanged after the rejected write.
    assert _run(store.load("m@x")).history_id == 100


def test_separate_mailboxes_dont_interfere():
    store = hc.InMemoryCheckpointStore()
    _run(store.save(hc.Checkpoint("a@x", 100)))
    _run(store.save(hc.Checkpoint("b@x", 5)))

    assert _run(store.load("a@x")).history_id == 100
    assert _run(store.load("b@x")).history_id == 5


# ---------------------------------------------------------------------------
# Resume contract — the T048 acceptance gate
# ---------------------------------------------------------------------------


def test_pod_restart_resumes_from_last_saved_history_id():
    """Simulates the pod-kill scenario: after `save()` returns, a fresh
    process loading the same mailbox sees exactly that id — not 0,
    not the next id, not an off-by-one."""

    persistent_state: dict[str, int] = {}

    # Pretend each "store" instance is a fresh process talking to the
    # same backing data. Reuses the in-memory impl by sharing its
    # private dict — exactly what the Postgres path simulates against
    # a real DB.
    s1 = hc.InMemoryCheckpointStore()
    s1._values = persistent_state
    _run(s1.save(hc.Checkpoint("m@x", 12345)))
    _run(s1.save(hc.Checkpoint("m@x", 12390)))

    # New "process" attaches to the same backing state.
    s2 = hc.InMemoryCheckpointStore()
    s2._values = persistent_state

    cp = _run(s2.load("m@x"))
    assert cp is not None
    assert cp.history_id == 12390  # exactly the last saved id


# ---------------------------------------------------------------------------
# PostgresCheckpointStore — exercise the SQL path with an asyncpg fake
# ---------------------------------------------------------------------------


class _FakeConn:
    def __init__(self, parent):
        self._parent = parent

    async def fetchrow(self, sql, *args):
        return self._parent.fetchrow(sql, *args)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None


class _FakePool:
    """Mimics the parts of ``asyncpg.Pool`` the store uses."""

    def __init__(self):
        self._rows: dict[str, int] = {}
        self.calls: list[tuple[str, tuple]] = []

    def acquire(self):
        pool = self

        class _Ctx:
            async def __aenter__(self_inner):
                return _FakeConn(pool)

            async def __aexit__(self_inner, *exc):
                return None

        return _Ctx()

    def fetchrow(self, sql, *args):
        self.calls.append((sql, args))
        if sql == hc.PostgresCheckpointStore.SELECT_SQL:
            mailbox = args[0]
            history_id = self._rows.get(mailbox)
            return None if history_id is None else {"history_id": history_id}
        if sql == hc.PostgresCheckpointStore.UPSERT_SQL:
            mailbox, history_id = args
            existing = self._rows.get(mailbox)
            if existing is not None and history_id < existing:
                # Mirrors `RETURNING` filtered out by the WHERE guard.
                return None
            self._rows[mailbox] = history_id
            return {"history_id": history_id}
        raise AssertionError(f"unexpected SQL: {sql!r}")


def test_postgres_store_round_trip():
    pool = _FakePool()
    store = hc.PostgresCheckpointStore(pool=pool)

    assert _run(store.load("m@x")) is None
    _run(store.save(hc.Checkpoint("m@x", 42)))
    cp = _run(store.load("m@x"))
    assert cp.history_id == 42


def test_postgres_store_rejects_backwards():
    pool = _FakePool()
    store = hc.PostgresCheckpointStore(pool=pool)
    _run(store.save(hc.Checkpoint("m@x", 100)))
    with pytest.raises(hc.MonotonicityViolation, match="backwards"):
        _run(store.save(hc.Checkpoint("m@x", 99)))
    assert pool._rows["m@x"] == 100  # untouched
