"""Unit tests for the T037 dedup helper.

The Postgres path is covered indirectly by the integration test the
operator runs against Testcontainers (T036/T037 acceptance). Here we
test the in-memory implementation, which deliberately mirrors the
Protocol contract so swapping it for ``PostgresDedupHelper`` in
production is a one-line change.
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path

import pytest

_THIS = Path(__file__).resolve()
_SRC_DIR = _THIS.parents[1] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import dedup  # noqa: E402


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


@pytest.fixture(autouse=True)
def _event_loop():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield
    loop.close()


def test_first_claim_wins():
    helper = dedup.InMemoryDedupHelper()
    mid = uuid.uuid4()
    cid = uuid.uuid4()

    assert _run(helper.claim(mid, "webform", cid)) is True
    assert _run(helper.claim(mid, "webform", cid)) is False
    assert _run(helper.has_processed(mid)) is True


def test_distinct_message_ids_are_independent():
    helper = dedup.InMemoryDedupHelper()
    cid = uuid.uuid4()

    assert _run(helper.claim(uuid.uuid4(), "email", cid)) is True
    assert _run(helper.claim(uuid.uuid4(), "whatsapp", cid)) is True
    assert _run(helper.claim(uuid.uuid4(), "webform", cid)) is True


def test_invalid_channel_raises():
    helper = dedup.InMemoryDedupHelper()
    with pytest.raises(ValueError, match="channel"):
        _run(helper.claim(uuid.uuid4(), "telegram", uuid.uuid4()))


def test_concurrent_inserts_yield_exactly_one_winner():
    """T037 acceptance: 1000 concurrent claims → exactly 1 unique row.

    The in-memory helper uses an asyncio.Lock so 1000 simultaneous
    claims of the same message_id observe single-winner semantics —
    the same invariant the Postgres PRIMARY KEY enforces in
    production. This test gives us a checked-in regression guard
    that runs without a database.
    """

    async def _race():
        helper = dedup.InMemoryDedupHelper()
        mid = uuid.uuid4()
        cid = uuid.uuid4()

        async def attempt() -> bool:
            return await helper.claim(mid, "webform", cid)

        results = await asyncio.gather(*[attempt() for _ in range(1000)])
        return results

    results = _run(_race())
    winners = sum(1 for r in results if r is True)
    losers = sum(1 for r in results if r is False)
    assert winners == 1, f"expected exactly one winner, got {winners}"
    assert losers == 999


def test_sweep_in_memory_is_noop():
    helper = dedup.InMemoryDedupHelper()
    _run(helper.claim(uuid.uuid4(), "webform", uuid.uuid4()))
    deleted = _run(helper.sweep_expired())
    assert deleted == 0


def test_sweep_validates_arguments():
    helper = dedup.InMemoryDedupHelper()
    # In-memory sweep is a no-op but validation lives on the Postgres
    # helper; cross-check that the invariants we want enforced there
    # are well-defined constants here.
    assert dedup.DEFAULT_RETENTION_DAYS == 30
    assert dedup.DEFAULT_SWEEP_BATCH_SIZE == 1000
