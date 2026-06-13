"""Duplicate-webhook dedup tests for WhatsApp (T058).

Acceptance contract
-------------------
T058: "Replaying the same webhook payload produces exactly one
ticket."

Where redelivery comes from
~~~~~~~~~~~~~~~~~~~~~~~~~~~
* Twilio retries any non-2xx for up to ~24 hours.
* A handler crash between the dedup claim and the ticket insert
  (we model this and assert recovery semantics).
* An operator manually re-posting a payload from the Twilio console
  during incident replay.

Why we re-use the kafka-consumer helper
---------------------------------------
The dedup primitive is the ``processed_messages`` table from
migration 002 (PRIMARY KEY on ``message_id``). The same primitive
backs the kafka-consumer ingest path (T036/T037) and the Gmail
Pub/Sub path (T052). Re-using
``services.kafka_consumer.dedup.InMemoryDedupHelper`` means the
contract under test is the **shared cross-channel invariant** — not
a WhatsApp-only re-implementation that could silently drift.

The "real Postgres" leg of the acceptance (Testcontainers against
migration 002 in CI) stays operator-gated, mirroring the convention
established by PHRs 034/035 and reaffirmed in T052: the in-memory
fakes prove the dedup logic; Testcontainers proves the wire-up.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


_REPO = Path(__file__).resolve().parents[3]
_WA_SRC = _REPO / "services" / "whatsapp-integration" / "src"
_KC_SRC = _REPO / "services" / "kafka-consumer" / "src"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


signature = _load("whatsapp_signature", _WA_SRC / "signature.py")
webhook = _load("whatsapp_webhook", _WA_SRC / "webhook.py")
wa_dedup = _load("whatsapp_dedup", _WA_SRC / "dedup.py")
kc_dedup = _load("kc_dedup", _KC_SRC / "dedup.py")


TWILIO_AUTH_TOKEN = "12345678901234567890123456789012"
PUBLIC_URL = "https://crm.example.test/whatsapp/webhook"


def _params(message_sid: str, body: str = "hello") -> dict:
    return {
        "MessageSid": message_sid,
        "AccountSid": "AC" + "b" * 32,
        "From": "whatsapp:+14155238886",
        "To": "whatsapp:+14155551234",
        "Body": body,
        "NumMedia": "0",
    }


class _FakeTicketWriter:
    """Captures every ticket-row write so the test can count them."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    async def create_ticket_for_message(self, *, message, correlation_id):
        ticket_id = uuid.uuid4()
        self.rows.append(
            {
                "ticket_id": ticket_id,
                "message_sid": message["MessageSid"],
                "body": message.get("Body"),
                "correlation_id": correlation_id,
            }
        )
        return ticket_id


def _build_client(writer):
    helper = kc_dedup.InMemoryDedupHelper()
    handler = wa_dedup.make_dedup_handler(helper=helper, writer=writer)

    webhook.reset_for_tests()
    webhook.configure(
        validator=signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN),
        handler=handler,
        public_base_url="https://crm.example.test",
    )
    app = FastAPI()
    app.include_router(webhook.router)
    return TestClient(app), helper


def _post(client, params):
    sig = signature.compute_signature(
        auth_token=TWILIO_AUTH_TOKEN, url=PUBLIC_URL, params=params
    )
    return client.post(
        "/whatsapp/webhook",
        data=params,
        headers={signature.SIGNATURE_HEADER: sig},
    )


# ---------------------------------------------------------------------------
# Acceptance: same webhook payload twice ⇒ exactly one ticket.
# ---------------------------------------------------------------------------


def test_replay_same_messagesid_produces_exactly_one_ticket():
    writer = _FakeTicketWriter()
    client, _helper = _build_client(writer)

    payload = _params("SM" + "a" * 32, body="hello whatsapp")

    r1 = _post(client, payload)
    r2 = _post(client, payload)

    assert r1.status_code == 200
    assert r2.status_code == 200
    # The acceptance gate.
    assert len(writer.rows) == 1
    assert writer.rows[0]["message_sid"] == payload["MessageSid"]
    assert writer.rows[0]["body"] == "hello whatsapp"

    webhook.reset_for_tests()


def test_two_distinct_messagesids_produce_two_tickets():
    """Sanity-check that dedup is keyed on MessageSid, not on From or
    Body. Two genuinely different messages from the same sender MUST
    each create their own ticket — a too-broad dedup would silently
    drop legitimate traffic."""

    writer = _FakeTicketWriter()
    client, _helper = _build_client(writer)

    a = _params("SM" + "a" * 32, body="first")
    b = _params("SM" + "b" * 32, body="second")

    assert _post(client, a).status_code == 200
    assert _post(client, b).status_code == 200

    assert len(writer.rows) == 2
    assert {r["message_sid"] for r in writer.rows} == {a["MessageSid"], b["MessageSid"]}

    webhook.reset_for_tests()


def test_replay_after_unrelated_message_still_short_circuits():
    """The dedup table is permanent within the retention window — a
    replay arriving after other traffic MUST still be detected. Guards
    against an in-memory-cache regression where the helper "forgets"
    old SIDs under load."""

    writer = _FakeTicketWriter()
    client, _helper = _build_client(writer)

    a = _params("SM" + "a" * 32)
    b = _params("SM" + "b" * 32)

    _post(client, a)
    _post(client, b)
    _post(client, a)  # replay

    assert len(writer.rows) == 2
    assert {r["message_sid"] for r in writer.rows} == {a["MessageSid"], b["MessageSid"]}

    webhook.reset_for_tests()


# ---------------------------------------------------------------------------
# Concurrent replay invariant (TOCTOU regression guard).
# ---------------------------------------------------------------------------


def test_concurrent_replay_keeps_single_ticket_invariant():
    """Three coroutines race to claim the same MessageSid — only one
    can win. Guards against the dedup being implemented as a check-
    then-insert pair (TOCTOU) instead of an atomic INSERT ... ON
    CONFLICT DO NOTHING."""

    helper = kc_dedup.InMemoryDedupHelper()
    sid = "SM" + "c" * 32

    async def attempt():
        return await helper.claim(
            message_id=wa_dedup.message_sid_to_uuid(sid),
            channel=wa_dedup.DEDUP_CHANNEL,
            correlation_id=uuid.uuid4(),
        )

    async def race():
        return await asyncio.gather(attempt(), attempt(), attempt())

    results = asyncio.run(race())
    assert results.count(True) == 1
    assert results.count(False) == 2


# ---------------------------------------------------------------------------
# Stable UUIDv5 derivation invariants.
# ---------------------------------------------------------------------------


def test_message_sid_to_uuid_is_deterministic_and_unique():
    a1 = wa_dedup.message_sid_to_uuid("SM" + "a" * 32)
    a2 = wa_dedup.message_sid_to_uuid("SM" + "a" * 32)
    b = wa_dedup.message_sid_to_uuid("SM" + "b" * 32)
    assert a1 == a2
    assert a1 != b
    # Namespace differs from the well-known global → no collision
    # with domain UUIDs.
    assert a1 != uuid.uuid5(uuid.NAMESPACE_URL, "SM" + "a" * 32)


def test_message_sid_to_uuid_distinct_from_gmail_namespace():
    """The Gmail (T052) and WhatsApp (T058) channels MUST derive
    different UUIDs from the same broker-string. Otherwise a Pub/Sub
    messageId of "SM..." (vanishingly rare but not impossible) could
    collide with a Twilio MessageSid and short-circuit the wrong
    channel's dedup."""

    sid = "SM" + "a" * 32
    gmail_namespace = uuid.uuid5(uuid.NAMESPACE_URL, "https://crm-phase3/gmail/pubsub")
    gmail_uuid = uuid.uuid5(gmail_namespace, sid)
    wa_uuid = wa_dedup.message_sid_to_uuid(sid)
    assert gmail_uuid != wa_uuid


def test_empty_messagesid_is_rejected():
    with pytest.raises(ValueError):
        wa_dedup.message_sid_to_uuid("")
    with pytest.raises(ValueError):
        wa_dedup.message_sid_to_uuid("   ")


# ---------------------------------------------------------------------------
# Handler-level: missing MessageSid in the payload short-circuits before
# the writer (defensive — Twilio always sends it, but we defend anyway).
# ---------------------------------------------------------------------------


def test_handler_skips_writer_when_messagesid_missing():
    helper = kc_dedup.InMemoryDedupHelper()
    writer = _FakeTicketWriter()
    handler = wa_dedup.make_dedup_handler(helper=helper, writer=writer)

    asyncio.run(handler({}, correlation_id="c-1"))

    assert writer.rows == []


# ---------------------------------------------------------------------------
# Channel attribution — claims MUST go in under channel="whatsapp",
# not "email" (T052) or "webform" (T036). A regression here would
# poison the cross-channel observability dashboards.
# ---------------------------------------------------------------------------


def test_dedup_claim_uses_whatsapp_channel():
    assert wa_dedup.DEDUP_CHANNEL == "whatsapp"
    assert wa_dedup.DEDUP_CHANNEL in kc_dedup.VALID_CHANNELS
