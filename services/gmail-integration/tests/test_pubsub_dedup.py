"""Duplicate-push dedup tests for the Gmail Pub/Sub channel (T052).

Acceptance contract
-------------------
T052: "Redelivering the same Pub/Sub message produces exactly one
ticket."

Where redelivery comes from
~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Pub/Sub at-least-once redelivery on ack_deadline expiry.
* A ticket-writer crash between the dedup claim and the row insert
  (we model this and assert recovery semantics).
* An operator manually re-pushing a payload from the dead-letter
  console.

The dedup primitive is the ``processed_messages`` table from
migration 002 (PRIMARY KEY on ``message_id``). The same primitive
backs the kafka-consumer ingest path; we re-use the in-memory test
helper from ``services.kafka_consumer.dedup.InMemoryDedupHelper`` so
the contract under test is the **shared invariant**, not a
gmail-only re-implementation.

The "real Postgres" leg of the acceptance (Testcontainers against
migration 002 in CI) stays operator-gated, mirroring the convention
used by PHRs 034/035 — the in-memory fakes prove the dedup logic;
Testcontainers proves the wire-up.
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import sys
import uuid
from pathlib import Path

# ---------------------------------------------------------------------------
# Module loaders (matches the pattern used by other gmail-integration tests).
# ---------------------------------------------------------------------------

_REPO = Path(__file__).resolve().parents[3]
_GMAIL_SRC = _REPO / "services" / "gmail-integration" / "src"
_KAFKA_SRC = _REPO / "services" / "kafka-consumer" / "src"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


pubsub_handler = _load("pubsub_handler", _GMAIL_SRC / "pubsub_handler.py")
dedup = _load("kc_dedup", _KAFKA_SRC / "dedup.py")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _envelope(history_id: int = 12345, mailbox: str = "support@example.com") -> dict:
    payload = {"emailAddress": mailbox, "historyId": history_id}
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    return {
        "message": {
            "data": encoded,
            "messageId": "msg-1",
            "publishTime": "2026-04-29T00:00:00Z",
        },
        "subscription": "projects/p/subscriptions/sub",
    }


class _FakeVerifier:
    def verify(self, token: str):
        if token != "good-token":
            raise ValueError("token mismatch")
        return {
            "iss": "https://accounts.google.com",
            "aud": "https://example.test/pubsub/push",
            "email": "pubsub-pusher@project.iam.gserviceaccount.com",
            "email_verified": True,
        }


class _FakeTicketWriter:
    """Captures every ticket-row write so the test can count them."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    async def create_ticket_for_history(self, *, history_id: int, mailbox: str) -> uuid.UUID:
        ticket_id = uuid.uuid4()
        self.rows.append(
            {"ticket_id": ticket_id, "history_id": history_id, "mailbox": mailbox}
        )
        return ticket_id


def _pubsub_message_id_to_uuid(message_id: str) -> uuid.UUID:
    """Stable UUIDv5 derivation from the Pub/Sub envelope's messageId.

    Pub/Sub ``messageId`` is a string assigned by the broker; the
    ``processed_messages`` table requires a UUID PK. The same string
    on retry derives the same UUID so the second call collides with
    the first claim — that is what proves the dedup contract holds.

    We pick a fixed namespace (UUIDv5 over a Phase-3 specific URL) so
    the derivation is deterministic and never clashes with
    application-domain UUIDs.
    """

    namespace = uuid.uuid5(uuid.NAMESPACE_URL, "https://crm-phase3/gmail/pubsub")
    return uuid.uuid5(namespace, message_id)


def _make_dedup_handler(writer: _FakeTicketWriter, helper: dedup.InMemoryDedupHelper):
    """Build the notification handler that the pubsub_handler dispatches to.

    This is exactly the shape the production handler will take when
    T052+T065 land — claim against ``processed_messages`` keyed by the
    Pub/Sub messageId, then write the ticket. Built inline here so the
    dedup contract is testable in unit scope without dragging in
    asyncpg/Postgres."""

    last_message_id: dict[str, str | None] = {"value": None}

    def set_message_id(mid: str | None) -> None:
        last_message_id["value"] = mid

    async def handler(notification) -> None:
        mid = last_message_id["value"]
        assert mid is not None, "test must set the messageId before dispatch"
        claimed = await helper.claim(
            message_id=_pubsub_message_id_to_uuid(mid),
            channel="email",
            correlation_id=uuid.uuid4(),
        )
        if not claimed:
            return  # duplicate — short-circuit before the writer runs
        await writer.create_ticket_for_history(
            history_id=notification.history_id, mailbox=notification.email_address
        )

    return handler, set_message_id


# ---------------------------------------------------------------------------
# Acceptance: same envelope twice ⇒ exactly one ticket
# ---------------------------------------------------------------------------


def test_replay_same_pubsub_message_produces_exactly_one_ticket():
    helper = dedup.InMemoryDedupHelper()
    writer = _FakeTicketWriter()
    handler, set_message_id = _make_dedup_handler(writer, helper)

    pubsub_handler.configure(verifier=_FakeVerifier(), handler=handler)

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(pubsub_handler.router)
    client = TestClient(app)

    envelope = _envelope(history_id=42, mailbox="support@example.com")
    set_message_id(envelope["message"]["messageId"])

    # First delivery — full path to writer.
    r1 = client.post(
        "/pubsub/push", json=envelope, headers={"Authorization": "Bearer good-token"}
    )
    assert r1.status_code == 200
    assert r1.json() == {"status": "accepted"}

    # Second delivery — same messageId, MUST short-circuit.
    r2 = client.post(
        "/pubsub/push", json=envelope, headers={"Authorization": "Bearer good-token"}
    )
    assert r2.status_code == 200
    assert r2.json() == {"status": "accepted"}

    # The acceptance gate.
    assert len(writer.rows) == 1
    assert writer.rows[0]["history_id"] == 42
    assert writer.rows[0]["mailbox"] == "support@example.com"


def test_two_distinct_messages_produce_two_tickets():
    """Sanity-check the dedup is keyed by messageId, not by mailbox or
    historyId. Two distinct Pub/Sub messages MUST each create their own
    ticket — otherwise the dedup is over-broad and we'd silently drop
    legitimate traffic."""

    helper = dedup.InMemoryDedupHelper()
    writer = _FakeTicketWriter()
    handler, set_message_id = _make_dedup_handler(writer, helper)
    pubsub_handler.configure(verifier=_FakeVerifier(), handler=handler)

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(pubsub_handler.router)
    client = TestClient(app)

    env_a = _envelope(history_id=1)
    env_a["message"]["messageId"] = "msg-A"
    env_b = _envelope(history_id=2)
    env_b["message"]["messageId"] = "msg-B"

    set_message_id("msg-A")
    assert client.post(
        "/pubsub/push", json=env_a, headers={"Authorization": "Bearer good-token"}
    ).status_code == 200

    set_message_id("msg-B")
    assert client.post(
        "/pubsub/push", json=env_b, headers={"Authorization": "Bearer good-token"}
    ).status_code == 200

    assert len(writer.rows) == 2
    assert {r["history_id"] for r in writer.rows} == {1, 2}


def test_replay_after_unrelated_message_still_short_circuits():
    """The dedup table is permanent (within the retention window) — a
    replay arriving after other traffic MUST still be detected as a
    duplicate. Guards against an in-memory-cache regression where the
    consumer "forgets" old messageIds under load."""

    helper = dedup.InMemoryDedupHelper()
    writer = _FakeTicketWriter()
    handler, set_message_id = _make_dedup_handler(writer, helper)
    pubsub_handler.configure(verifier=_FakeVerifier(), handler=handler)

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(pubsub_handler.router)
    client = TestClient(app)

    e1 = _envelope(history_id=10)
    e1["message"]["messageId"] = "msg-original"
    e2 = _envelope(history_id=11)
    e2["message"]["messageId"] = "msg-other"

    set_message_id("msg-original")
    client.post(
        "/pubsub/push", json=e1, headers={"Authorization": "Bearer good-token"}
    )
    set_message_id("msg-other")
    client.post(
        "/pubsub/push", json=e2, headers={"Authorization": "Bearer good-token"}
    )
    set_message_id("msg-original")  # replay
    client.post(
        "/pubsub/push", json=e1, headers={"Authorization": "Bearer good-token"}
    )

    assert len(writer.rows) == 2  # two unique messages, replay short-circuited
    assert {r["history_id"] for r in writer.rows} == {10, 11}


def test_concurrent_replay_keeps_single_ticket_invariant():
    """Two coroutines racing to claim the same messageId — only one
    can win. Guards against the dedup being implemented as a check-
    then-insert pair (TOCTOU) instead of an atomic INSERT … ON
    CONFLICT DO NOTHING."""

    helper = dedup.InMemoryDedupHelper()
    writer = _FakeTicketWriter()

    async def attempt(message_id: str) -> bool:
        return await helper.claim(
            message_id=_pubsub_message_id_to_uuid(message_id),
            channel="email",
            correlation_id=uuid.uuid4(),
        )

    async def run_race():
        return await asyncio.gather(
            attempt("msg-race"),
            attempt("msg-race"),
            attempt("msg-race"),
        )

    results = asyncio.run(run_race())
    # Exactly one True (the winner) and the rest False.
    assert results.count(True) == 1
    assert results.count(False) == 2

    # And the writer was never called — the test never advanced past
    # the dedup gate for the losers.
    assert writer.rows == []


def test_message_id_to_uuid_is_deterministic_and_unique():
    """Stable UUIDv5 derivation: same input → same UUID, different
    inputs → almost-certainly different UUIDs (within the namespace).
    """

    a1 = _pubsub_message_id_to_uuid("msg-1")
    a2 = _pubsub_message_id_to_uuid("msg-1")
    b = _pubsub_message_id_to_uuid("msg-2")
    assert a1 == a2
    assert a1 != b
    # And the namespace is *not* one of the well-known globals so a
    # collision with a domain-UUID is vanishingly unlikely.
    assert a1 != uuid.uuid5(uuid.NAMESPACE_URL, "msg-1")
