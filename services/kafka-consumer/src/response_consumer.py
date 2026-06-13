"""Response consumer (T038).

Consumes the `tickets.created` topic that T036 publishes, runs the
response agent to draft a reply, persists the outbound interaction,
and publishes one `outbound.<channel>` event so the per-channel
sender (web form confirmation page reload, Gmail outbound, WhatsApp
outbound) can deliver the reply.

End-to-end correlation invariant:

    The `correlation_id` extracted from the inbound event is carried
    verbatim through the response Kafka headers AND the outbound
    payload, so a single Tempo trace + a single Loki query lights up
    the entire request-response loop. T030's smoke runner relies on
    this — one curl produces a fully-stitched trace because every
    hop reuses the same id.

Idempotency:

    The dedup primitive is the same `processed_messages` table from
    migration 002 (T037 helper). The response consumer claims under
    a synthetic `message_id` derived from `ticket_id` + a
    `response:` namespace so a redelivered `tickets.created` produces
    exactly one outbound event even if the broker hands us the same
    record twice.

Like the ingest consumer this module is dependency-injected — the
response agent, dedup helper, ticket-row writer, and Kafka publisher
are all Protocol-typed, so the unit test can run in-process against
fakes without standing up a broker.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Iterable, Optional, Protocol

logger = logging.getLogger(__name__)

TICKETS_CREATED_TOPIC = "tickets.created"
OUTBOUND_TOPIC_PREFIX = "outbound"

RESPONSE_DEDUP_NAMESPACE = "response"


@dataclass
class TicketCreatedEvent:
    """Typed view of the JSON body T036 publishes on `tickets.created`."""

    ticket_id: uuid.UUID
    ticket_number: str
    customer_id: uuid.UUID
    channel: str
    intent_label: str
    intent_confidence: float
    correlation_id: uuid.UUID
    message_id: uuid.UUID

    @classmethod
    def from_kafka_value(cls, value: bytes) -> "TicketCreatedEvent":
        body = json.loads(value.decode("utf-8"))
        intent = body.get("intent", {}) or {}
        return cls(
            ticket_id=uuid.UUID(body["ticket_id"]),
            ticket_number=str(body["ticket_number"]),
            customer_id=uuid.UUID(body["customer_id"]),
            channel=str(body["channel"]),
            intent_label=str(intent.get("label", "general")),
            intent_confidence=float(intent.get("confidence", 0.0)),
            correlation_id=uuid.UUID(body["correlation_id"]),
            message_id=uuid.UUID(body["message_id"]),
        )


@dataclass
class ResponseDraft:
    """Output of the response agent."""

    body: str
    response_type: str = "reply"  # reply | template | escalation


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


class ResponseAgent(Protocol):
    async def draft(self, event: TicketCreatedEvent) -> ResponseDraft:
        ...


class OutboundWriter(Protocol):
    async def record_outbound_interaction(
        self,
        event: TicketCreatedEvent,
        draft: ResponseDraft,
    ) -> uuid.UUID:
        """Insert into ``interactions`` with direction='outbound'.
        Returns the new interaction id."""


class Publisher(Protocol):
    async def publish(
        self,
        topic: str,
        value: bytes,
        key: bytes | None = None,
        headers: list[tuple[str, bytes]] | None = None,
    ) -> None:
        ...


class DedupHelperLike(Protocol):
    async def claim(
        self,
        message_id: uuid.UUID,
        channel: str,
        correlation_id: uuid.UUID,
    ) -> bool:
        ...


# ---------------------------------------------------------------------------
# Stub response agent — real OpenAI Agents SDK wiring lands later.
# ---------------------------------------------------------------------------


class StubResponseAgent:
    """Deterministic placeholder so T038 runs end-to-end today."""

    async def draft(self, event: TicketCreatedEvent) -> ResponseDraft:
        intent = event.intent_label
        if intent == "billing":
            body = (
                f"Thanks for reaching out about your billing question. "
                f"Your ticket {event.ticket_number} is with our billing team and "
                f"you'll get a reply within 1 business day."
            )
            response_type = "reply"
        elif intent == "technical":
            body = (
                f"Thanks for reporting this — we've opened ticket "
                f"{event.ticket_number} and our support team is on it. "
                f"Expect a follow-up within 4 business hours."
            )
            response_type = "reply"
        elif intent == "account":
            body = (
                f"We've received your account request (ticket "
                f"{event.ticket_number}). For security we'll verify your "
                f"identity before making changes; a teammate will reach out shortly."
            )
            response_type = "reply"
        else:
            body = (
                f"Thanks for getting in touch — ticket {event.ticket_number} is "
                f"open and a teammate will review it shortly."
            )
            response_type = "reply"
        return ResponseDraft(body=body, response_type=response_type)


# ---------------------------------------------------------------------------
# Postgres outbound writer
# ---------------------------------------------------------------------------


class PostgresOutboundWriter:
    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def record_outbound_interaction(
        self,
        event: TicketCreatedEvent,
        draft: ResponseDraft,
    ) -> uuid.UUID:
        interaction_id = uuid.uuid4()
        async with self._pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO interactions (id, ticket_id, customer_id, channel, "
                "direction, message_text) VALUES ($1, $2, $3, $4, 'outbound', $5)",
                interaction_id,
                event.ticket_id,
                event.customer_id,
                event.channel,
                draft.body,
            )
        return interaction_id


# ---------------------------------------------------------------------------
# Core handler
# ---------------------------------------------------------------------------


@dataclass
class ResponseResult:
    ticket_id: uuid.UUID
    skipped_duplicate: bool
    interaction_id: Optional[uuid.UUID] = None
    outbound_topic: Optional[str] = None


def _response_dedup_key(ticket_id: uuid.UUID) -> uuid.UUID:
    """Synthesise a stable dedup id for the response side.

    Using a deterministic UUIDv5 keyed on ticket_id keeps the dedup
    rows separate from the inbound `message_id` claims (which sit at
    the same PK), so re-processing a `tickets.created` event won't
    collide with the original ingest claim.
    """

    namespace = uuid.UUID("e4d3b2a1-0000-0000-0000-000000000000")
    return uuid.uuid5(namespace, f"{RESPONSE_DEDUP_NAMESPACE}:{ticket_id}")


async def process_record(
    *,
    raw_value: bytes,
    raw_key: bytes | None,
    raw_headers: Iterable[tuple[str, bytes]],
    dedup: DedupHelperLike,
    response_agent: ResponseAgent,
    outbound_writer: OutboundWriter,
    publisher: Publisher,
) -> ResponseResult:
    """Idempotent end-to-end response generation for one record."""

    event = TicketCreatedEvent.from_kafka_value(raw_value)

    response_dedup_id = _response_dedup_key(event.ticket_id)
    claimed = await dedup.claim(
        message_id=response_dedup_id,
        channel=event.channel,
        correlation_id=event.correlation_id,
    )
    if not claimed:
        logger.info(
            "duplicate tickets.created dropped ticket_id=%s correlation_id=%s",
            event.ticket_id,
            event.correlation_id,
        )
        return ResponseResult(ticket_id=event.ticket_id, skipped_duplicate=True)

    draft = await response_agent.draft(event)
    interaction_id = await outbound_writer.record_outbound_interaction(event, draft)

    outbound_topic = f"{OUTBOUND_TOPIC_PREFIX}.{event.channel}"
    outbound_event = {
        "ticket_id": str(event.ticket_id),
        "ticket_number": event.ticket_number,
        "customer_id": str(event.customer_id),
        "channel": event.channel,
        "interaction_id": str(interaction_id),
        "response_type": draft.response_type,
        "body": draft.body,
        "correlation_id": str(event.correlation_id),
        "message_id": str(event.message_id),
    }
    await publisher.publish(
        outbound_topic,
        value=json.dumps(outbound_event, separators=(",", ":")).encode("utf-8"),
        key=str(event.ticket_id).encode("utf-8"),
        headers=[
            ("correlation_id", str(event.correlation_id).encode("utf-8")),
            ("message_id", str(event.message_id).encode("utf-8")),
            ("channel", event.channel.encode("utf-8")),
            ("response_type", draft.response_type.encode("utf-8")),
        ],
    )
    return ResponseResult(
        ticket_id=event.ticket_id,
        skipped_duplicate=False,
        interaction_id=interaction_id,
        outbound_topic=outbound_topic,
    )


# ---------------------------------------------------------------------------
# Runtime loop
# ---------------------------------------------------------------------------


async def run_consumer(
    *,
    bootstrap_servers: str,
    group_id: str,
    topic: str = TICKETS_CREATED_TOPIC,
    dedup: DedupHelperLike,
    response_agent: ResponseAgent,
    outbound_writer: OutboundWriter,
    publisher: Publisher,
    stop_event: Optional[asyncio.Event] = None,
    on_record: Optional[Callable[[ResponseResult], Awaitable[None]]] = None,
) -> None:
    from aiokafka import AIOKafkaConsumer  # type: ignore

    stop_event = stop_event or asyncio.Event()
    consumer = AIOKafkaConsumer(
        topic,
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
                    raw_key=msg.key,
                    raw_headers=msg.headers or [],
                    dedup=dedup,
                    response_agent=response_agent,
                    outbound_writer=outbound_writer,
                    publisher=publisher,
                )
                if on_record is not None:
                    await on_record(result)
                await consumer.commit()
            except Exception:
                logger.exception(
                    "response failure; record will be redelivered offset=%s",
                    msg.offset,
                )
    finally:
        await consumer.stop()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def main() -> None:  # pragma: no cover - integration only
    bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    group_id = os.getenv("KAFKA_RESPONSE_GROUP_ID", "crm-response-consumer")
    pg_dsn = os.getenv(
        "POSTGRES_DSN",
        "postgresql://postgres:postgres@localhost:5432/crm_phase2",
    )

    import asyncpg  # type: ignore
    from aiokafka import AIOKafkaProducer  # type: ignore

    from .dedup import PostgresDedupHelper

    pool = await asyncpg.create_pool(pg_dsn, min_size=1, max_size=8)
    producer = AIOKafkaProducer(
        bootstrap_servers=bootstrap,
        enable_idempotence=True,
        acks="all",
    )
    await producer.start()

    class _ProducerAdapter:
        async def publish(self, topic, value, key=None, headers=None):
            await producer.send_and_wait(topic, value=value, key=key, headers=headers)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        try:
            loop.add_signal_handler(getattr(signal, sig_name), stop_event.set)
        except (NotImplementedError, AttributeError):
            pass

    try:
        await run_consumer(
            bootstrap_servers=bootstrap,
            group_id=group_id,
            dedup=PostgresDedupHelper(pool),
            response_agent=StubResponseAgent(),
            outbound_writer=PostgresOutboundWriter(pool),
            publisher=_ProducerAdapter(),
            stop_event=stop_event,
        )
    finally:
        await producer.stop()
        await pool.close()


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(main())


__all__ = [
    "TICKETS_CREATED_TOPIC",
    "OUTBOUND_TOPIC_PREFIX",
    "TicketCreatedEvent",
    "ResponseDraft",
    "ResponseResult",
    "ResponseAgent",
    "OutboundWriter",
    "Publisher",
    "DedupHelperLike",
    "StubResponseAgent",
    "PostgresOutboundWriter",
    "process_record",
    "run_consumer",
    "main",
]
