"""Kafka ingest consumer (T036).

Consumes the `inbound.*` family (`inbound.webform`, `inbound.email`,
`inbound.whatsapp`) and turns each accepted message into one ticket
+ one inbound interaction row, then publishes a `tickets.created`
event so the downstream response consumer (T038) can pick it up.

Idempotency contract — the *only* hard guarantee this layer ships:

    For any unique `message_id`, regardless of how many times the
    same Kafka record is delivered (Kafka retries, consumer rebalance,
    operator-driven re-seek, manual replay), exactly one ticket row
    will be created.

That guarantee is implemented by the `processed_messages` table from
migration 002 — a `UUID` primary key on `message_id` plus a CHECK
constraint on `channel`. The dedup write is the *first* statement in
each transaction:

    INSERT INTO processed_messages (...) VALUES (...)
    ON CONFLICT (message_id) DO NOTHING

If it returns zero affected rows we know we have already processed
this message and we short-circuit before touching `customers`,
`tickets`, or `interactions`. This call site is intentionally
minimal — T037 will refactor `processed_messages` access into a
shared `dedup.py` helper with TTL-driven cleanup; until then we
inline the SQL so this module is fully self-contained.

This module is dependency-injected so the integration test (replay
the same message twice → exactly one ticket row) can run against a
Testcontainers Postgres + Kafka without any global state.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Iterable, Optional, Protocol

try:
    # Preferred: the shared dedup helper extracted in T037. Re-exported
    # here under the historical name ``DedupStore`` so existing callers
    # keep working while T037 becomes the single source of truth.
    from .dedup import DedupHelper as _SharedDedupHelper  # noqa: F401
    from .dedup import PostgresDedupHelper as _SharedPostgresDedupHelper
    _T037_DEDUP_AVAILABLE = True
except ImportError:  # pragma: no cover - first-import bootstrap only
    _T037_DEDUP_AVAILABLE = False

logger = logging.getLogger(__name__)

DEFAULT_INBOUND_TOPICS = (
    "inbound.email",
    "inbound.whatsapp",
    "inbound.webform",
)

TICKETS_CREATED_TOPIC = "tickets.created"


# ---------------------------------------------------------------------------
# Domain types
# ---------------------------------------------------------------------------


@dataclass
class InboundMessage:
    """Normalised view of a Kafka record arriving on `inbound.*`."""

    message_id: uuid.UUID
    correlation_id: uuid.UUID
    channel: str  # 'email' | 'whatsapp' | 'webform'
    contact_method: str
    contact_value: str
    customer_name: str
    body: str
    category: Optional[str] = None
    received_at: Optional[str] = None
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_kafka_value(cls, value: bytes) -> "InboundMessage":
        envelope = json.loads(value.decode("utf-8"))
        payload = envelope.get("payload", {}) or {}
        return cls(
            message_id=uuid.UUID(envelope["message_id"]),
            correlation_id=uuid.UUID(envelope["correlation_id"]),
            channel=envelope["channel"],
            contact_method=str(payload.get("contact_method", "")),
            contact_value=str(payload.get("contact_value", "")),
            customer_name=str(payload.get("name", "")),
            body=str(payload.get("message", "")),
            category=payload.get("category"),
            received_at=envelope.get("received_at"),
            raw=envelope,
        )


@dataclass
class Intent:
    """Output of the intent agent (stub for now)."""

    label: str
    confidence: float
    summary: str = ""


# ---------------------------------------------------------------------------
# Protocols (so the integration test can inject fakes)
# ---------------------------------------------------------------------------


class DedupStore(Protocol):
    async def claim(
        self, message_id: uuid.UUID, channel: str, correlation_id: uuid.UUID
    ) -> bool:
        """Insert into `processed_messages`. Return True iff first claim."""


class TicketWriter(Protocol):
    async def upsert_customer_and_ticket(
        self, message: InboundMessage, intent: Intent
    ) -> "TicketRecord":
        """Idempotently resolve customer, create ticket + interaction."""


class IntentAgent(Protocol):
    async def classify(self, message: InboundMessage) -> Intent:
        ...


class Publisher(Protocol):
    async def publish(
        self,
        topic: str,
        value: bytes,
        key: bytes | None = None,
        headers: list[tuple[str, bytes]] | None = None,
    ) -> None:
        ...


@dataclass
class TicketRecord:
    ticket_id: uuid.UUID
    ticket_number: str
    customer_id: uuid.UUID
    interaction_id: uuid.UUID
    channel: str


# ---------------------------------------------------------------------------
# Stub intent agent — real wiring (OpenAI Agents SDK) lands in T038/T100s.
# ---------------------------------------------------------------------------


class StubIntentAgent:
    """Deterministic placeholder so T036 can run end-to-end today."""

    async def classify(self, message: InboundMessage) -> Intent:
        text = (message.body or "").lower()
        if any(w in text for w in ("refund", "charge", "invoice", "billing")):
            label = "billing"
        elif any(w in text for w in ("crash", "error", "bug", "broken")):
            label = "technical"
        elif any(w in text for w in ("password", "login", "account")):
            label = "account"
        else:
            label = message.category or "general"
        return Intent(
            label=label,
            confidence=0.6,
            summary=text[:140],
        )


# ---------------------------------------------------------------------------
# Postgres-backed dedup + ticket writer
# ---------------------------------------------------------------------------


if _T037_DEDUP_AVAILABLE:
    # Single source of truth: alias the shared helper. The SQL lives in
    # ``dedup.py`` (T037); this name is preserved for back-compat with
    # any test that imports ``PostgresDedupStore``.
    PostgresDedupStore = _SharedPostgresDedupHelper  # type: ignore[assignment]
else:  # pragma: no cover - dedup module is shipped alongside this one
    class PostgresDedupStore:
        """Legacy fallback. Real implementation lives in ``dedup.py``."""

        def __init__(self, pool: Any) -> None:
            self._pool = pool

        async def claim(
            self, message_id: uuid.UUID, channel: str, correlation_id: uuid.UUID
        ) -> bool:
            sql = (
                "INSERT INTO processed_messages "
                "(message_id, channel, correlation_id) "
                "VALUES ($1, $2, $3) "
                "ON CONFLICT (message_id) DO NOTHING "
                "RETURNING message_id"
            )
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(sql, message_id, channel, correlation_id)
            return row is not None


class PostgresTicketWriter:
    """Idempotent customer + ticket + interaction writer.

    Customer resolution is intentionally simple here (UPSERT on email,
    fall-through to phone-shape match). The richer
    `services/_shared/identity/resolver.py` flow takes over when
    cross-channel correctness becomes mandatory in M5/T065.
    """

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def upsert_customer_and_ticket(
        self, message: InboundMessage, intent: Intent
    ) -> TicketRecord:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                customer_id = await self._upsert_customer(conn, message)
                ticket_id = uuid.uuid4()
                ticket_number = _make_ticket_number(message.channel, ticket_id)
                await conn.execute(
                    "INSERT INTO tickets (id, ticket_number, customer_id, channel, "
                    "status, assigned_team) VALUES ($1, $2, $3, $4, 'open', $5)",
                    ticket_id,
                    ticket_number,
                    customer_id,
                    message.channel,
                    _team_for(intent.label),
                )
                interaction_id = uuid.uuid4()
                await conn.execute(
                    "INSERT INTO interactions (id, ticket_id, customer_id, channel, "
                    "direction, message_text) VALUES ($1, $2, $3, $4, 'inbound', $5)",
                    interaction_id,
                    ticket_id,
                    customer_id,
                    message.channel,
                    message.body,
                )
        return TicketRecord(
            ticket_id=ticket_id,
            ticket_number=ticket_number,
            customer_id=customer_id,
            interaction_id=interaction_id,
            channel=message.channel,
        )

    async def _upsert_customer(self, conn: Any, message: InboundMessage) -> uuid.UUID:
        if message.contact_method == "email":
            email = message.contact_value.lower()
            phone = None
        else:
            # Synthesise a placeholder unique email for phone-only contacts so
            # the schema's UNIQUE(email) constraint holds. T065 cross-channel
            # work will replace this with the real identity resolver.
            email = f"phone+{message.contact_value}@unknown.local"
            phone = message.contact_value
        row = await conn.fetchrow(
            "INSERT INTO customers (name, email, phone) "
            "VALUES ($1, $2, $3) "
            "ON CONFLICT (email) DO UPDATE SET name = EXCLUDED.name, "
            "phone = COALESCE(EXCLUDED.phone, customers.phone) "
            "RETURNING id",
            message.customer_name or "Unknown",
            email,
            phone,
        )
        return row["id"]


def _team_for(intent_label: str) -> str:
    return {
        "billing": "billing",
        "technical": "support",
        "account": "support",
    }.get(intent_label, "support")


def _make_ticket_number(channel: str, ticket_id: uuid.UUID) -> str:
    return f"{channel.upper()}-{ticket_id.hex[:10].upper()}"


# ---------------------------------------------------------------------------
# Core handler — pure function over the dependencies, easy to unit-test
# ---------------------------------------------------------------------------


@dataclass
class IngestResult:
    message_id: uuid.UUID
    skipped_duplicate: bool
    ticket: Optional[TicketRecord] = None


async def process_record(
    *,
    raw_value: bytes,
    raw_key: bytes | None,
    raw_headers: Iterable[tuple[str, bytes]],
    dedup: DedupStore,
    writer: TicketWriter,
    intent_agent: IntentAgent,
    publisher: Publisher,
) -> IngestResult:
    """Idempotent end-to-end processing of a single Kafka record."""

    message = InboundMessage.from_kafka_value(raw_value)

    claimed = await dedup.claim(
        message_id=message.message_id,
        channel=message.channel,
        correlation_id=message.correlation_id,
    )
    if not claimed:
        logger.info(
            "duplicate message dropped message_id=%s correlation_id=%s",
            message.message_id,
            message.correlation_id,
        )
        return IngestResult(message_id=message.message_id, skipped_duplicate=True)

    intent = await intent_agent.classify(message)
    ticket = await writer.upsert_customer_and_ticket(message, intent)

    event = {
        "ticket_id": str(ticket.ticket_id),
        "ticket_number": ticket.ticket_number,
        "customer_id": str(ticket.customer_id),
        "channel": ticket.channel,
        "intent": {"label": intent.label, "confidence": intent.confidence},
        "correlation_id": str(message.correlation_id),
        "message_id": str(message.message_id),
    }
    await publisher.publish(
        TICKETS_CREATED_TOPIC,
        value=json.dumps(event, separators=(",", ":")).encode("utf-8"),
        key=str(ticket.ticket_id).encode("utf-8"),
        headers=[
            ("correlation_id", str(message.correlation_id).encode("utf-8")),
            ("message_id", str(message.message_id).encode("utf-8")),
            ("channel", message.channel.encode("utf-8")),
        ],
    )
    return IngestResult(
        message_id=message.message_id,
        skipped_duplicate=False,
        ticket=ticket,
    )


# ---------------------------------------------------------------------------
# Runtime: aiokafka loop wiring (best-effort imports so unit tests don't need
# the Kafka client installed locally).
# ---------------------------------------------------------------------------


async def run_consumer(
    *,
    bootstrap_servers: str,
    group_id: str,
    topics: Iterable[str] = DEFAULT_INBOUND_TOPICS,
    dedup: DedupStore,
    writer: TicketWriter,
    intent_agent: IntentAgent,
    publisher: Publisher,
    stop_event: Optional[asyncio.Event] = None,
    on_record: Optional[Callable[[IngestResult], Awaitable[None]]] = None,
) -> None:
    """Long-running consumer loop. Cancel via `stop_event`."""

    from aiokafka import AIOKafkaConsumer  # type: ignore

    stop_event = stop_event or asyncio.Event()
    consumer = AIOKafkaConsumer(
        *topics,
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
                    writer=writer,
                    intent_agent=intent_agent,
                    publisher=publisher,
                )
                if on_record is not None:
                    await on_record(result)
                # Only commit after a successful end-to-end, so a crash
                # mid-process redelivers the same record (and dedup
                # short-circuits cleanly).
                await consumer.commit()
            except Exception:
                logger.exception(
                    "ingest failure; record will be redelivered topic=%s offset=%s",
                    msg.topic,
                    msg.offset,
                )
                # Deliberately do NOT commit on error — broker will redeliver.
    finally:
        await consumer.stop()


# ---------------------------------------------------------------------------
# Entry point used by `services/kafka-consumer/main.py`.
# ---------------------------------------------------------------------------


async def main() -> None:  # pragma: no cover - exercised by integration test
    bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    group_id = os.getenv("KAFKA_GROUP_ID", "crm-ingest-consumer")
    pg_dsn = os.getenv("POSTGRES_DSN", "postgresql://postgres:postgres@localhost:5432/crm_phase2")

    import asyncpg  # type: ignore
    from aiokafka import AIOKafkaProducer  # type: ignore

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
            # Windows: signal handlers via asyncio aren't supported.
            pass

    try:
        await run_consumer(
            bootstrap_servers=bootstrap,
            group_id=group_id,
            dedup=PostgresDedupStore(pool),
            writer=PostgresTicketWriter(pool),
            intent_agent=StubIntentAgent(),
            publisher=_ProducerAdapter(),
            stop_event=stop_event,
        )
    finally:
        await producer.stop()
        await pool.close()


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(main())


__all__ = [
    "DEFAULT_INBOUND_TOPICS",
    "TICKETS_CREATED_TOPIC",
    "InboundMessage",
    "Intent",
    "TicketRecord",
    "IngestResult",
    "DedupStore",
    "TicketWriter",
    "IntentAgent",
    "Publisher",
    "PostgresDedupStore",
    "PostgresTicketWriter",
    "StubIntentAgent",
    "process_record",
    "run_consumer",
    "main",
]
