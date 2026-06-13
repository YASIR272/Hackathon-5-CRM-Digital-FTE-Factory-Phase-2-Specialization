"""Unit tests for the T036 ingest consumer.

These tests run against in-memory fakes — no Postgres or Kafka needed.
The Testcontainers integration test (replay against a real broker +
real DB) is operator-gated by design.
"""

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

import ingest_consumer as ic  # noqa: E402


def _envelope(message_id: uuid.UUID, correlation_id: uuid.UUID) -> bytes:
    body = {
        "message_id": str(message_id),
        "correlation_id": str(correlation_id),
        "channel": "webform",
        "received_at": "2026-04-26T10:00:00+00:00",
        "client_ip": "10.0.0.1",
        "user_agent": "pytest",
        "payload": {
            "name": "Alice Test",
            "contact_method": "email",
            "contact_value": "alice@example.com",
            "category": "billing",
            "message": "I was double-charged for my March invoice please refund.",
        },
    }
    return json.dumps(body).encode("utf-8")


class _MemDedup:
    def __init__(self) -> None:
        self.seen: set[uuid.UUID] = set()

    async def claim(self, message_id, channel, correlation_id):
        if message_id in self.seen:
            return False
        self.seen.add(message_id)
        return True


class _MemWriter:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    async def upsert_customer_and_ticket(self, message, intent):
        ticket_id = uuid.uuid4()
        record = ic.TicketRecord(
            ticket_id=ticket_id,
            ticket_number=f"WEBFORM-{ticket_id.hex[:10].upper()}",
            customer_id=uuid.uuid4(),
            interaction_id=uuid.uuid4(),
            channel=message.channel,
        )
        self.calls.append((message.message_id, intent.label))
        return record


class _MemPublisher:
    def __init__(self) -> None:
        self.events: list[tuple] = []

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


def test_first_record_creates_ticket():
    dedup = _MemDedup()
    writer = _MemWriter()
    publisher = _MemPublisher()
    mid = uuid.uuid4()
    cid = uuid.uuid4()

    result = _run(
        ic.process_record(
            raw_value=_envelope(mid, cid),
            raw_key=str(mid).encode(),
            raw_headers=[],
            dedup=dedup,
            writer=writer,
            intent_agent=ic.StubIntentAgent(),
            publisher=publisher,
        )
    )

    assert result.skipped_duplicate is False
    assert result.ticket is not None
    assert len(writer.calls) == 1
    assert len(publisher.events) == 1
    topic, _value, _key, headers = publisher.events[0]
    assert topic == ic.TICKETS_CREATED_TOPIC
    header_keys = {h[0] for h in headers}
    assert {"correlation_id", "message_id", "channel"}.issubset(header_keys)


def test_replay_same_message_short_circuits():
    """Acceptance for T036: replay → exactly one ticket row."""
    dedup = _MemDedup()
    writer = _MemWriter()
    publisher = _MemPublisher()
    mid = uuid.uuid4()
    cid = uuid.uuid4()
    payload = _envelope(mid, cid)

    first = _run(
        ic.process_record(
            raw_value=payload,
            raw_key=str(mid).encode(),
            raw_headers=[],
            dedup=dedup,
            writer=writer,
            intent_agent=ic.StubIntentAgent(),
            publisher=publisher,
        )
    )
    second = _run(
        ic.process_record(
            raw_value=payload,
            raw_key=str(mid).encode(),
            raw_headers=[],
            dedup=dedup,
            writer=writer,
            intent_agent=ic.StubIntentAgent(),
            publisher=publisher,
        )
    )

    assert first.skipped_duplicate is False
    assert second.skipped_duplicate is True
    assert second.ticket is None
    assert len(writer.calls) == 1, "duplicate should not write a second ticket"
    assert len(publisher.events) == 1, "duplicate should not republish"


def test_intent_routing_labels_billing():
    agent = ic.StubIntentAgent()
    msg = ic.InboundMessage(
        message_id=uuid.uuid4(),
        correlation_id=uuid.uuid4(),
        channel="webform",
        contact_method="email",
        contact_value="x@y.com",
        customer_name="Q",
        body="I want a refund for my invoice",
    )
    intent = _run(agent.classify(msg))
    assert intent.label == "billing"
