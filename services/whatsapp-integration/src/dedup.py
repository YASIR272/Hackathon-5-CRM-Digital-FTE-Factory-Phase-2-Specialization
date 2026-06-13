"""WhatsApp dedup-by-MessageSid binding (T058).

Phase 3, Sub-phase 5 — WhatsApp Channel.

What this module is
-------------------
A thin binding layer between Twilio's ``MessageSid`` (a string like
``"SM" + 32 hex chars`` assigned by Twilio's broker) and the shared
``processed_messages`` dedup primitive from migration 002 / T037.

The dedup helper itself (``services.kafka_consumer.dedup``) takes a
``uuid.UUID`` for ``message_id`` because the column is a UUID PK —
it cannot accept a Twilio SID directly. Rather than widen the
helper's signature for one channel, we derive a stable UUIDv5 from
the MessageSid here. Same string in → same UUID out → second claim
collides with the first → exactly one ticket. That is the entire
T058 acceptance proof.

Why a fixed namespace
---------------------
``uuid.uuid5(NAMESPACE_URL, "SM...")`` would technically work but
collides freely with any other code that happens to UUIDv5 the same
SID under the same namespace. We pin a Phase-3-specific namespace
("https://crm-phase3/whatsapp/messagesid") so the derivation is
deterministic, idiomatic, and **distinct** from the Gmail pubsub
namespace ("https://crm-phase3/gmail/pubsub" — see T052) so the
two channels never collide on each other's IDs.

Why a separate module from webhook.py
-------------------------------------
The webhook (T056) is the security boundary — its only job is
verify-then-dispatch. The dedup helper is the idempotency boundary —
it owns the "exactly one ticket" invariant. Splitting them keeps
the webhook trivially mockable in T056's tests (a noop handler
suffices) and lets T058's tests exercise the dedup contract through
the full HTTP path with a real handler.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Awaitable, Callable, Mapping, Protocol

logger = logging.getLogger(__name__)

# Pinned namespace — must NEVER change after the first migration of
# this code into production, or already-deduped MessageSids would
# rederive to a fresh UUID and slip past the gate. Keep this string
# byte-for-byte stable.
WHATSAPP_MESSAGE_SID_NAMESPACE = uuid.uuid5(
    uuid.NAMESPACE_URL, "https://crm-phase3/whatsapp/messagesid"
)

# Channel name passed to the shared dedup helper. Must be one of
# ``services.kafka_consumer.dedup.VALID_CHANNELS`` ({"email",
# "whatsapp", "webform"}) — server-side CHECK constraint enforces
# the same set, so a typo here would surface as an asyncpg
# CheckViolationError at the first claim.
DEDUP_CHANNEL = "whatsapp"


def message_sid_to_uuid(message_sid: str) -> uuid.UUID:
    """Stable UUIDv5 derivation from a Twilio MessageSid.

    Same string → same UUID, different strings → different UUIDs
    (within the namespace). Empty / whitespace-only SIDs raise
    :class:`ValueError` so the caller cannot accidentally collapse
    every "missing SID" payload onto a single dedup row.
    """

    if not message_sid or not message_sid.strip():
        raise ValueError("message_sid must be a non-empty string")
    return uuid.uuid5(WHATSAPP_MESSAGE_SID_NAMESPACE, message_sid)


# ---------------------------------------------------------------------------
# Ticket writer protocol
# ---------------------------------------------------------------------------


class TicketWriter(Protocol):
    """Side-effecting writer the handler invokes on first-claim only.

    The production implementation lives outside this module (it
    spans the API service's `tickets`/`interactions` tables and the
    shared identity resolver) — keeping it as a Protocol here means
    T058's tests can assert on a fake writer's call count without
    importing asyncpg.
    """

    async def create_ticket_for_message(
        self,
        *,
        message: Mapping[str, str],
        correlation_id: uuid.UUID,
    ) -> uuid.UUID:
        ...


# ---------------------------------------------------------------------------
# Dedup helper protocol — re-stated locally so this module doesn't
# need to import the kafka-consumer package (which would force a
# package layout coupling). The kafka-consumer's
# `InMemoryDedupHelper` and `PostgresDedupHelper` both satisfy this
# protocol structurally.
# ---------------------------------------------------------------------------


class DedupHelper(Protocol):
    async def claim(
        self,
        message_id: uuid.UUID,
        channel: str,
        correlation_id: uuid.UUID,
    ) -> bool:
        ...


# ---------------------------------------------------------------------------
# Handler factory
# ---------------------------------------------------------------------------


def make_dedup_handler(
    *,
    helper: DedupHelper,
    writer: TicketWriter,
    correlation_id_factory: Callable[[str], uuid.UUID] | None = None,
) -> Callable[..., Awaitable[None]]:
    """Build a webhook MessageHandler that deduplicates by MessageSid.

    The returned coroutine has the shape T056's
    :class:`MessageHandler` Protocol expects::

        async def handler(message, *, correlation_id: str) -> None

    On every invocation:

    1. Derive a UUIDv5 from ``message["MessageSid"]`` via
       :func:`message_sid_to_uuid`.
    2. Call ``helper.claim(...)``. The helper's ``INSERT ... ON
       CONFLICT DO NOTHING`` semantics mean exactly one caller wins
       per MessageSid; everyone else gets ``False``.
    3. If ``claim`` returned ``False``, log the dedup hit and
       short-circuit — the writer MUST NOT run.
    4. Otherwise, invoke ``writer.create_ticket_for_message(...)``.

    ``correlation_id`` arriving from the webhook is a string (it can
    be the MessageSid itself, an ingress-supplied trace ID, or a
    pre-allocated UUID). The dedup helper requires a ``uuid.UUID``,
    so we convert via ``correlation_id_factory`` (defaults to
    UUIDv5 over the MessageSid namespace — same string → same
    correlation_id, useful for tracing replays).
    """

    if correlation_id_factory is None:
        correlation_id_factory = _default_correlation_id

    async def handler(
        message: Mapping[str, str], *, correlation_id: str
    ) -> None:
        sid = message.get("MessageSid", "")
        if not sid:
            logger.warning(
                "whatsapp message missing MessageSid; cannot dedup",
                extra={
                    "event": "whatsapp.dedup.missing_sid",
                    "correlation_id": correlation_id,
                },
            )
            return

        message_uuid = message_sid_to_uuid(sid)
        cid_uuid = correlation_id_factory(correlation_id)

        claimed = await helper.claim(
            message_id=message_uuid,
            channel=DEDUP_CHANNEL,
            correlation_id=cid_uuid,
        )
        if not claimed:
            logger.info(
                "whatsapp duplicate suppressed",
                extra={
                    "event": "whatsapp.dedup.duplicate",
                    "message_sid": sid,
                    "correlation_id": correlation_id,
                },
            )
            return

        ticket_id = await writer.create_ticket_for_message(
            message=message, correlation_id=cid_uuid
        )
        logger.info(
            "whatsapp ticket created",
            extra={
                "event": "whatsapp.ticket.created",
                "message_sid": sid,
                "ticket_id": str(ticket_id),
                "correlation_id": correlation_id,
            },
        )

    return handler


def _default_correlation_id(correlation_id: str) -> uuid.UUID:
    """Default string→UUID coercion for correlation_id values.

    Three cases, in order:

    1. Already a valid UUID string → parse it.
    2. Looks like a Twilio MessageSid (starts with ``SM``) → derive
       via :func:`message_sid_to_uuid` so a replay of the same SID
       carries the same correlation_id (useful for trace lookups).
    3. Otherwise → UUIDv5 over the same WhatsApp namespace so the
       derivation is still deterministic.
    """

    try:
        return uuid.UUID(correlation_id)
    except (ValueError, AttributeError):
        if correlation_id and correlation_id.startswith("SM"):
            return message_sid_to_uuid(correlation_id)
        return uuid.uuid5(WHATSAPP_MESSAGE_SID_NAMESPACE, correlation_id or "unknown")


__all__ = [
    "DEDUP_CHANNEL",
    "DedupHelper",
    "TicketWriter",
    "WHATSAPP_MESSAGE_SID_NAMESPACE",
    "make_dedup_handler",
    "message_sid_to_uuid",
]
