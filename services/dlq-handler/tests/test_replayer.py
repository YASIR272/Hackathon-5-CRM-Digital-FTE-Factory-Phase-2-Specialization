"""Unit tests for the T039 DLQ replayer + parker."""

from __future__ import annotations

import asyncio
import base64
import json
import sys
import uuid
from pathlib import Path

import pytest

_THIS = Path(__file__).resolve()
_SRC_DIR = _THIS.parents[1] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import parker as parker_mod  # noqa: E402
import replayer  # noqa: E402


def _envelope_bytes(
    *,
    original_topic: str = "inbound.webform",
    original_value: bytes = b'{"hello":"world"}',
    error_kind: str = replayer.TRANSIENT,
    error_reason: str = "openai_5xx",
    error_message: str = "OpenAI returned 503",
    attempt: int = 1,
    correlation_id: uuid.UUID | None = None,
    headers: list[tuple[str, str]] | None = None,
    key: bytes | None = None,
) -> bytes:
    body = {
        "original_topic": original_topic,
        "original_value": base64.b64encode(original_value).decode("ascii"),
        "original_key": (
            base64.b64encode(key).decode("ascii") if key is not None else None
        ),
        "original_headers": headers or [],
        "error": {
            "kind": error_kind,
            "reason": error_reason,
            "message": error_message,
        },
        "attempt": attempt,
        "correlation_id": str(correlation_id or uuid.uuid4()),
        "first_seen_at": "2026-04-27T00:00:00Z",
    }
    return json.dumps(body).encode("utf-8")


class _MemPublisher:
    def __init__(self) -> None:
        self.events: list = []

    async def publish(self, topic, value, key=None, headers=None):
        self.events.append((topic, value, key, headers))


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


@pytest.fixture(autouse=True)
def _event_loop():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield
    loop.close()


# ---------------------------------------------------------------------------
# Replayer decision tree
# ---------------------------------------------------------------------------


def test_transient_under_budget_is_replayed_to_origin():
    publisher = _MemPublisher()
    store = parker_mod.InMemoryParkStore()
    parker = parker_mod.Parker(store)

    payload = _envelope_bytes(
        original_value=b'{"message_id":"abc"}',
        error_kind=replayer.TRANSIENT,
        attempt=1,
    )
    result = _run(
        replayer.process_record(
            raw_value=payload,
            publisher=publisher,
            parker=parker,
            max_attempts=3,
        )
    )

    assert result.decision == "replayed"
    assert result.target_topic == "inbound.webform"
    assert len(publisher.events) == 1
    topic, value, _key, _headers = publisher.events[0]
    assert topic == "inbound.webform"
    assert value == b'{"message_id":"abc"}'
    assert store.records == []


def test_permanent_envelope_is_parked_not_replayed():
    publisher = _MemPublisher()
    store = parker_mod.InMemoryParkStore()
    parker = parker_mod.Parker(store)

    payload = _envelope_bytes(
        error_kind=replayer.PERMANENT,
        error_reason="schema_validation_failed",
    )
    result = _run(
        replayer.process_record(
            raw_value=payload,
            publisher=publisher,
            parker=parker,
        )
    )

    assert result.decision == "parked"
    assert publisher.events == []
    assert len(store.records) == 1
    assert store.records[0].park_reason == "schema_validation_failed"
    assert store.records[0].error_kind == replayer.PERMANENT


def test_transient_at_max_attempts_is_exhausted_and_parked():
    publisher = _MemPublisher()
    store = parker_mod.InMemoryParkStore()
    parker = parker_mod.Parker(store)

    payload = _envelope_bytes(error_kind=replayer.TRANSIENT, attempt=3)
    result = _run(
        replayer.process_record(
            raw_value=payload,
            publisher=publisher,
            parker=parker,
            max_attempts=3,
        )
    )

    assert result.decision == "exhausted"
    assert publisher.events == []
    assert len(store.records) == 1
    assert store.records[0].park_reason.startswith("max_attempts_reached:")


def test_unknown_error_kind_is_parked_safely():
    publisher = _MemPublisher()
    store = parker_mod.InMemoryParkStore()
    parker = parker_mod.Parker(store)

    payload = _envelope_bytes(error_kind="weird_state")
    result = _run(
        replayer.process_record(
            raw_value=payload,
            publisher=publisher,
            parker=parker,
        )
    )

    assert result.decision == "parked"
    assert publisher.events == []
    assert "unknown_error_kind" in store.records[0].park_reason


def test_unparseable_envelope_is_parked_with_synthesised_id():
    publisher = _MemPublisher()
    store = parker_mod.InMemoryParkStore()
    parker = parker_mod.Parker(store)

    result = _run(
        replayer.process_record(
            raw_value=b"not even json{{{",
            publisher=publisher,
            parker=parker,
        )
    )

    assert result.decision == "parked"
    assert publisher.events == []
    assert len(store.records) == 1
    assert store.records[0].park_reason == "dlq_envelope_unparseable"


def test_replay_preserves_correlation_id_header():
    publisher = _MemPublisher()
    store = parker_mod.InMemoryParkStore()
    parker = parker_mod.Parker(store)
    cid = uuid.uuid4()

    payload = _envelope_bytes(
        correlation_id=cid,
        headers=[["correlation_id", str(cid)], ["channel", "webform"]],
        key=b"some-key",
    )
    _run(
        replayer.process_record(
            raw_value=payload,
            publisher=publisher,
            parker=parker,
        )
    )

    _topic, _value, key, headers = publisher.events[0]
    assert key == b"some-key"
    assert headers is not None
    decoded = {k: v.decode("utf-8") for k, v in headers}
    assert decoded["correlation_id"] == str(cid)
    assert decoded["channel"] == "webform"


# ---------------------------------------------------------------------------
# Depth alerter
# ---------------------------------------------------------------------------


class _StaticSampler:
    def __init__(self, depths: list[dict[str, int]]) -> None:
        self._depths = depths
        self.idx = 0

    async def sample(self) -> dict[str, int]:
        if self.idx < len(self._depths):
            value = self._depths[self.idx]
            self.idx += 1
        else:
            value = self._depths[-1]
        return value


class _RecordingNotifier:
    def __init__(self) -> None:
        self.calls: list[tuple[str, int, float]] = []

    async def notify(self, *, topic: str, depth: int, since_seconds: float) -> None:
        self.calls.append((topic, depth, since_seconds))


class _ManualClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_depth_alerter_fires_after_window():
    clock = _ManualClock()
    sampler = _StaticSampler(
        [
            {"inbound.webform.dlq": 5, "inbound.gmail.dlq": 0},
            {"inbound.webform.dlq": 5, "inbound.gmail.dlq": 0},
            {"inbound.webform.dlq": 5, "inbound.gmail.dlq": 0},
        ]
    )
    notifier = _RecordingNotifier()
    alerter = parker_mod.DepthAlerter(
        sampler=sampler,
        notifier=notifier,
        window_seconds=300.0,
        clock=clock,
    )

    # t=0 — first observation, no alert (start of window).
    fired = _run(alerter.tick())
    assert fired == []
    assert notifier.calls == []

    # t=200s — still inside the window.
    clock.now = 200.0
    fired = _run(alerter.tick())
    assert fired == []
    assert notifier.calls == []

    # t=400s — window crossed, should fire exactly once.
    clock.now = 400.0
    fired = _run(alerter.tick())
    assert len(fired) == 1
    assert notifier.calls[0][0] == "inbound.webform.dlq"
    assert notifier.calls[0][1] == 5
    assert notifier.calls[0][2] >= 300.0


def test_depth_alerter_resets_when_topic_drains():
    clock = _ManualClock()
    sampler = _StaticSampler(
        [
            {"inbound.webform.dlq": 1},
            {"inbound.webform.dlq": 0},  # drained
            {"inbound.webform.dlq": 1},  # back to non-zero — fresh window
        ]
    )
    notifier = _RecordingNotifier()
    alerter = parker_mod.DepthAlerter(
        sampler=sampler,
        notifier=notifier,
        window_seconds=300.0,
        clock=clock,
    )

    _run(alerter.tick())  # t=0, first non-zero
    clock.now = 100.0
    _run(alerter.tick())  # drained — state reset
    clock.now = 200.0
    _run(alerter.tick())  # new first non-zero observation
    clock.now = 350.0  # only 150s into the new window
    fired = _run(alerter.tick())

    assert fired == []
    assert notifier.calls == []


def test_depth_alerter_does_not_double_alert_within_window():
    clock = _ManualClock()
    sampler = _StaticSampler(
        [
            {"inbound.webform.dlq": 3},
            {"inbound.webform.dlq": 3},
            {"inbound.webform.dlq": 3},
            {"inbound.webform.dlq": 3},
        ]
    )
    notifier = _RecordingNotifier()
    alerter = parker_mod.DepthAlerter(
        sampler=sampler,
        notifier=notifier,
        window_seconds=300.0,
        clock=clock,
    )

    _run(alerter.tick())  # t=0
    clock.now = 400.0
    _run(alerter.tick())  # first alert
    clock.now = 500.0
    _run(alerter.tick())  # within the same window — no second alert
    clock.now = 800.0
    _run(alerter.tick())  # past the window again — re-alert

    assert len(notifier.calls) == 2
