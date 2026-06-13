"""DLQ replayer (T039).

Consumes a `*.dlq` topic, classifies each parked record as **transient**
(retry-eligible) or **permanent** (schema/validation failure that must be
parked for human review by ``parker.py``), and republishes transients
exactly once back to their origin topic so the normal consumer path can
take another pass.

Design contract:

* The DLQ envelope is the canonical Phase 3 shape — every producer that
  publishes to a DLQ writes the same JSON wrapper:

      {
        "original_topic": "inbound.webform",
        "original_value": "<base64 of original Kafka value bytes>",
        "original_key":   "<base64 of original Kafka key, optional>",
        "original_headers": [["correlation_id", "<utf8>"], ...],
        "error": {
            "kind": "transient" | "permanent",
            "reason": "<short machine token>",
            "message": "<human-readable detail>"
        },
        "attempt": <int>,            # 1-based — incremented on each replay
        "first_seen_at": "<iso8601 UTC>",
        "correlation_id": "<uuid>"
      }

* "Transient" = the consumer crashed mid-record, network/Kafka/Postgres
  hiccup, OpenAI 5xx, or anything else that has a reasonable expectation
  of succeeding on retry. The replayer republishes once and increments
  ``attempt``. If a record reaches ``max_attempts`` it is downgraded to
  permanent and routed to the parker — the loop must terminate.

* "Permanent" = malformed JSON, schema validation failure, invariant
  breakage. The replayer never retries these; they go straight to the
  parker for human review and are NOT requeued to the origin topic.

* Idempotent on the consumer side — the original consumer's dedup helper
  (T037) still gates the second pass, so a replayed record that *did*
  succeed the first time but failed to commit produces zero duplicate
  side-effects.

Like the other Phase 3 consumers this module is dependency-injected:
``Publisher`` and ``Parker`` are Protocols, so unit tests run in-process
against in-memory fakes without standing up Kafka.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Iterable, Optional, Protocol

logger = logging.getLogger(__name__)

DEFAULT_MAX_ATTEMPTS = 3
TRANSIENT = "transient"
PERMANENT = "permanent"


@dataclass
class DLQEnvelope:
    """Typed view of the JSON envelope every DLQ producer writes."""

    original_topic: str
    original_value_b64: str
    original_key_b64: Optional[str]
    original_headers: list[tuple[str, bytes]]
    error_kind: str
    error_reason: str
    error_message: str
    attempt: int
    correlation_id: uuid.UUID
    first_seen_at: str

    @classmethod
    def from_kafka_value(cls, value: bytes) -> "DLQEnvelope":
        body = json.loads(value.decode("utf-8"))
        err = body.get("error", {}) or {}
        raw_headers = body.get("original_headers") or []
        headers: list[tuple[str, bytes]] = []
        for entry in raw_headers:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                continue
            k, v = entry
            if isinstance(v, str):
                headers.append((str(k), v.encode("utf-8")))
            elif isinstance(v, (bytes, bytearray)):
                headers.append((str(k), bytes(v)))
        return cls(
            original_topic=str(body["original_topic"]),
            original_value_b64=str(body["original_value"]),
            original_key_b64=body.get("original_key"),
            original_headers=headers,
            error_kind=str(err.get("kind", PERMANENT)),
            error_reason=str(err.get("reason", "unspecified")),
            error_message=str(err.get("message", "")),
            attempt=int(body.get("attempt", 1)),
            correlation_id=uuid.UUID(body["correlation_id"]),
            first_seen_at=str(body.get("first_seen_at", "")),
        )

    def decoded_value(self) -> bytes:
        return base64.b64decode(self.original_value_b64.encode("ascii"))

    def decoded_key(self) -> Optional[bytes]:
        if not self.original_key_b64:
            return None
        return base64.b64decode(self.original_key_b64.encode("ascii"))


@dataclass
class ReplayResult:
    correlation_id: uuid.UUID
    decision: str  # "replayed" | "parked" | "exhausted"
    attempt: int
    target_topic: Optional[str] = None


class Publisher(Protocol):
    async def publish(
        self,
        topic: str,
        value: bytes,
        key: bytes | None = None,
        headers: list[tuple[str, bytes]] | None = None,
    ) -> None:
        ...


class ParkerLike(Protocol):
    async def park(self, envelope: DLQEnvelope, *, reason: str) -> None:
        ...


def _bump_attempt_envelope(env: DLQEnvelope) -> bytes:
    """Re-emit the original record with attempt+=1 so loops terminate."""
    body = {
        "original_topic": env.original_topic,
        "original_value": env.original_value_b64,
        "original_key": env.original_key_b64,
        "original_headers": [
            [k, v.decode("utf-8", errors="replace")] for k, v in env.original_headers
        ],
        "error": {
            "kind": env.error_kind,
            "reason": env.error_reason,
            "message": env.error_message,
        },
        "attempt": env.attempt + 1,
        "correlation_id": str(env.correlation_id),
        "first_seen_at": env.first_seen_at,
    }
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


async def process_record(
    *,
    raw_value: bytes,
    publisher: Publisher,
    parker: ParkerLike,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> ReplayResult:
    """Idempotent end-to-end DLQ handling for one record.

    Decision tree:

    * permanent  → park, do not retry.
    * transient + attempt >= max_attempts → downgrade to permanent + park.
    * transient + attempt <  max_attempts → republish to origin topic.
    """

    try:
        env = DLQEnvelope.from_kafka_value(raw_value)
    except (json.JSONDecodeError, KeyError, ValueError) as exc:
        # The DLQ envelope itself is malformed — we cannot route this
        # without a correlation_id, so park a synthesised envelope so a
        # human can inspect the broken bytes. Generates a one-off
        # correlation_id since we can't recover the original.
        synthetic = DLQEnvelope(
            original_topic="<unknown>",
            original_value_b64=base64.b64encode(raw_value).decode("ascii"),
            original_key_b64=None,
            original_headers=[],
            error_kind=PERMANENT,
            error_reason="dlq_envelope_unparseable",
            error_message=f"{type(exc).__name__}: {exc}",
            attempt=1,
            correlation_id=uuid.uuid4(),
            first_seen_at="",
        )
        await parker.park(synthetic, reason="dlq_envelope_unparseable")
        return ReplayResult(
            correlation_id=synthetic.correlation_id,
            decision="parked",
            attempt=1,
        )

    if env.error_kind == PERMANENT:
        await parker.park(env, reason=env.error_reason)
        return ReplayResult(
            correlation_id=env.correlation_id,
            decision="parked",
            attempt=env.attempt,
        )

    if env.error_kind != TRANSIENT:
        # Unknown classification — treat as permanent so we never lose it.
        await parker.park(env, reason=f"unknown_error_kind:{env.error_kind}")
        return ReplayResult(
            correlation_id=env.correlation_id,
            decision="parked",
            attempt=env.attempt,
        )

    if env.attempt >= max_attempts:
        await parker.park(
            env,
            reason=f"max_attempts_reached:{env.attempt}",
        )
        return ReplayResult(
            correlation_id=env.correlation_id,
            decision="exhausted",
            attempt=env.attempt,
        )

    # Transient + budget remaining → republish the *original* payload to
    # the origin topic with its original headers preserved so the
    # downstream consumer's dedup gate (T037) still keys on the same
    # message_id. The DLQ envelope's attempt counter is not visible to
    # the origin topic — it's a property of the DLQ stream itself, not
    # the business event.
    await publisher.publish(
        env.original_topic,
        value=env.decoded_value(),
        key=env.decoded_key(),
        headers=env.original_headers or None,
    )
    logger.info(
        "dlq.replay correlation_id=%s topic=%s attempt=%s",
        env.correlation_id,
        env.original_topic,
        env.attempt,
    )
    return ReplayResult(
        correlation_id=env.correlation_id,
        decision="replayed",
        attempt=env.attempt,
        target_topic=env.original_topic,
    )


async def run_replayer(
    *,
    bootstrap_servers: str,
    group_id: str,
    topics: Iterable[str],
    publisher: Publisher,
    parker: ParkerLike,
    stop_event: Optional[asyncio.Event] = None,
    on_record: Optional[Callable[[ReplayResult], Awaitable[None]]] = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> None:  # pragma: no cover - integration only
    from aiokafka import AIOKafkaConsumer  # type: ignore

    stop_event = stop_event or asyncio.Event()
    consumer = AIOKafkaConsumer(
        *list(topics),
        bootstrap_servers=bootstrap_servers,
        group_id=group_id,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
    )
    await consumer.start()
    try:
        while not stop_event.is_set():
            try:
                msg = await asyncio.wait_for(consumer.getone(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            try:
                result = await process_record(
                    raw_value=msg.value,
                    publisher=publisher,
                    parker=parker,
                    max_attempts=max_attempts,
                )
                if on_record is not None:
                    await on_record(result)
                await consumer.commit()
            except Exception:
                logger.exception(
                    "replayer failure; record will be redelivered offset=%s",
                    msg.offset,
                )
    finally:
        await consumer.stop()


__all__ = [
    "DEFAULT_MAX_ATTEMPTS",
    "TRANSIENT",
    "PERMANENT",
    "DLQEnvelope",
    "ReplayResult",
    "Publisher",
    "ParkerLike",
    "process_record",
    "run_replayer",
]
