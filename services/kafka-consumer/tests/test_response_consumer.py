"""Unit tests for the T038 response consumer."""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path

import pytest

_THIS = Path(__file__).resolve()
_SRC_DIR = _THIS.parents[1] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import dedup  # noqa: E402
import response_consumer as rc  # noqa: E402


def _ticket_event_bytes(
    ticket_id: uuid.UUID,
    correlation_id: uuid.UUID,
    message_id: uuid.UUID,
    channel: str = "webform",
    intent_label: str = "billing",
) -> bytes:
    body = {
        "ticket_id": str(ticket_id),
        "ticket_number": f"{channel.upper()}-{ticket_id.hex[:10].upper()}",
        "customer_id": str(uuid.uuid4()),
        "channel": channel,
        "intent": {"label": intent_label, "confidence": 0.8},
        "correlation_id": str(correlation_id),
        "message_id": str(message_id),
    }
    return json.dumps(body).encode("utf-8")


class _MemWriter:
    def __init__(self) -> None:
        self.calls: list = []

    async def record_outbound_interaction(self, event, draft):
        interaction_id = uuid.uuid4()
        self.calls.append((event.ticket_id, draft.response_type, draft.body))
        return interaction_id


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


def test_first_record_publishes_outbound():
    helper = dedup.InMemoryDedupHelper()
    writer = _MemWriter()
    publisher = _MemPublisher()
    tid = uuid.uuid4()
    cid = uuid.uuid4()
    mid = uuid.uuid4()

    result = _run(
        rc.process_record(
            raw_value=_ticket_event_bytes(tid, cid, mid),
            raw_key=str(tid).encode(),
            raw_headers=[],
            dedup=helper,
            response_agent=rc.StubResponseAgent(),
            outbound_writer=writer,
            publisher=publisher,
        )
    )

    assert result.skipped_duplicate is False
    assert result.outbound_topic == "outbound.webform"
    assert len(writer.calls) == 1
    assert len(publisher.events) == 1
    topic, value, _key, headers = publisher.events[0]
    assert topic == "outbound.webform"
    body = json.loads(value)
    assert body["correlation_id"] == str(cid)
    assert body["message_id"] == str(mid)
    header_keys = {h[0] for h in headers}
    assert {"correlation_id", "message_id", "channel", "response_type"}.issubset(
        header_keys
    )


def test_replay_short_circuits():
    helper = dedup.InMemoryDedupHelper()
    writer = _MemWriter()
    publisher = _MemPublisher()
    tid = uuid.uuid4()
    cid = uuid.uuid4()
    mid = uuid.uuid4()
    payload = _ticket_event_bytes(tid, cid, mid)

    first = _run(
        rc.process_record(
            raw_value=payload,
            raw_key=str(tid).encode(),
            raw_headers=[],
            dedup=helper,
            response_agent=rc.StubResponseAgent(),
            outbound_writer=writer,
            publisher=publisher,
        )
    )
    second = _run(
        rc.process_record(
            raw_value=payload,
            raw_key=str(tid).encode(),
            raw_headers=[],
            dedup=helper,
            response_agent=rc.StubResponseAgent(),
            outbound_writer=writer,
            publisher=publisher,
        )
    )

    assert first.skipped_duplicate is False
    assert second.skipped_duplicate is True
    assert second.interaction_id is None
    assert len(writer.calls) == 1
    assert len(publisher.events) == 1


def test_correlation_id_preserved_through_loop():
    """Single Tempo trace invariant: same correlation_id ingest → response."""
    helper = dedup.InMemoryDedupHelper()
    writer = _MemWriter()
    publisher = _MemPublisher()
    tid = uuid.uuid4()
    cid = uuid.uuid4()
    mid = uuid.uuid4()

    _run(
        rc.process_record(
            raw_value=_ticket_event_bytes(tid, cid, mid, channel="email"),
            raw_key=str(tid).encode(),
            raw_headers=[],
            dedup=helper,
            response_agent=rc.StubResponseAgent(),
            outbound_writer=writer,
            publisher=publisher,
        )
    )

    _topic, _value, _key, headers = publisher.events[0]
    cid_header = next(h[1] for h in headers if h[0] == "correlation_id")
    assert cid_header.decode() == str(cid)


def test_response_dedup_key_does_not_collide_with_message_id():
    """Response dedup must occupy a different PK space than ingest."""
    tid = uuid.uuid4()
    response_key = rc._response_dedup_key(tid)
    assert response_key != tid
    # Deterministic across calls.
    assert rc._response_dedup_key(tid) == response_key


def test_intent_routing_picks_template_per_label():
    agent = rc.StubResponseAgent()
    for label in ("billing", "technical", "account", "general"):
        event = rc.TicketCreatedEvent(
            ticket_id=uuid.uuid4(),
            ticket_number="TEST-1",
            customer_id=uuid.uuid4(),
            channel="webform",
            intent_label=label,
            intent_confidence=0.9,
            correlation_id=uuid.uuid4(),
            message_id=uuid.uuid4(),
        )
        draft = _run(agent.draft(event))
        assert draft.body
        assert draft.response_type == "reply"
