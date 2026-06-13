"""WhatsApp outbound sender with 24-hour session-window guard (T059).

Phase 3, Sub-phase 5 — WhatsApp Channel.

Why this exists
---------------
WhatsApp Business has a hard policy boundary: a business may send a
**free-form** message to a customer only inside a 24-hour rolling
window that opens when the customer last messaged the business. Once
that window closes, only **approved message templates** (HSM /
"template messages" in Twilio's vocabulary) may be sent — and Twilio
enforces this server-side, returning a `63016` (or similar 4xx) on
any free-form attempt. Sending a free-form message after the window
has expired is therefore both (a) a guaranteed failure and (b) a
policy violation that risks the WABA being suspended.

This module owns the **client-side** half of that contract: track
when the customer last messaged us, decide on every outbound whether
the window is open, and either:

  * inside the window → send the agent-authored free-form body as-is,
  * outside the window → either substitute an approved template
    (``OutboundDecision.use_template``) or suppress the send entirely
    (``OutboundDecision.suppress``) depending on operator policy.

Acceptance gate (T059)
----------------------
"Integration test confirms outbound is suppressed (or uses an
approved template) when session window is expired."
⇒ Provable in unit scope via the deterministic ``Clock`` Protocol +
``InMemorySessionStore`` + ``InMemoryTwilioSendClient`` test doubles
below. Live "real Twilio Sandbox round-trip" stays operator-gated
behind the same ``TwilioSendClient`` Protocol the tests substitute.

House-style notes (mirrors gmail-integration T049)
--------------------------------------------------
* Dependency-injected ``TwilioSendClient`` Protocol with a real
  ``twilio.rest``-backed adapter (lazy-imported) and an
  ``InMemoryTwilioSendClient`` test double.
* ``Clock`` Protocol so the 24-hour window logic is testable without
  ``freeze_time`` / monkey-patching ``datetime.utcnow``.
* ``SessionStore`` Protocol — production binding will be a Postgres
  table keyed on ``customer_phone``; the in-memory variant lives
  beside the production class for unit tests and is the contract under
  test.
* Single canonical structured log lines for each decision branch:
  ``whatsapp.outbound.sent``, ``whatsapp.outbound.template_used``,
  ``whatsapp.outbound.suppressed``, ``whatsapp.outbound.send_failed``.
"""

from __future__ import annotations

import logging
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Mapping, Optional, Protocol

logger = logging.getLogger(__name__)

__all__ = [
    "Clock",
    "InMemorySessionStore",
    "InMemoryTwilioSendClient",
    "OutboundDecision",
    "OutboundReply",
    "OutboundResult",
    "SESSION_WINDOW",
    "SYSTEM_CLOCK",
    "SessionStore",
    "SessionWindowGuard",
    "TwilioRestSendClient",
    "TwilioSendClient",
    "WhatsAppOutboundSender",
]


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# WhatsApp's 24-hour customer-care window. Documented at
# https://www.twilio.com/docs/whatsapp/key-concepts#window-rules.
# Pinned as a module constant (not configurable) — the value is
# enforced by Twilio server-side, so making it tunable would only
# create a footgun where the local clock disagrees with the platform.
SESSION_WINDOW: timedelta = timedelta(hours=24)


# ---------------------------------------------------------------------------
# Clock seam — every datetime call goes through here
# ---------------------------------------------------------------------------


class Clock(Protocol):
    """Time-of-day seam.

    Production impl is :data:`SYSTEM_CLOCK`; unit tests substitute a
    deterministic implementation that returns whatever timestamp the
    test wants. Keeps the 24-hour window math testable without
    ``freeze_time`` monkey-patching.
    """

    def now(self) -> datetime:
        ...


class _SystemClock:
    def now(self) -> datetime:  # pragma: no cover - trivial
        return datetime.now(tz=timezone.utc)


SYSTEM_CLOCK: Clock = _SystemClock()


# ---------------------------------------------------------------------------
# Session store — tracks "last inbound from customer X"
# ---------------------------------------------------------------------------


class SessionStore(Protocol):
    """Records when a customer last messaged us, per phone number.

    Production binding is a Postgres-backed implementation against a
    ``whatsapp_sessions`` table (keyed on customer phone, with the
    last-inbound timestamp). The in-memory variant lives beside it for
    unit tests so the 24-hour window contract is the **shared
    invariant** between dev and prod.

    The receiver (T056) calls :meth:`record_inbound` from the dedup
    handler (T058) on first-claim, so duplicates do not artificially
    extend the window.
    """

    async def record_inbound(self, *, customer_phone: str, at: datetime) -> None:
        ...

    async def last_inbound_at(self, *, customer_phone: str) -> Optional[datetime]:
        ...


class InMemorySessionStore:
    """Test seam — same Protocol shape, no Postgres required.

    Stores the most recent inbound timestamp per normalised phone
    number. Idempotent: ``record_inbound`` overwrites the previous
    value only when the new timestamp is later (so a delayed Kafka
    redelivery from a slower consumer cannot rewind the window).
    """

    def __init__(self) -> None:
        self._last: dict[str, datetime] = {}

    async def record_inbound(self, *, customer_phone: str, at: datetime) -> None:
        previous = self._last.get(customer_phone)
        if previous is None or at > previous:
            self._last[customer_phone] = at

    async def last_inbound_at(self, *, customer_phone: str) -> Optional[datetime]:
        return self._last.get(customer_phone)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OutboundReply:
    """The agent-authored reply, before window-policy is applied."""

    to_phone: str
    """Customer phone in Twilio's `whatsapp:+E.164` format."""

    from_phone: str
    """Business phone in Twilio's `whatsapp:+E.164` format."""

    body_text: str
    """Free-form body the response agent produced."""

    template_sid: Optional[str] = None
    """Approved-template SID to fall back to outside the 24h window.

    If ``None`` and the window is closed, the sender suppresses the
    outbound entirely rather than risk a Twilio rejection."""

    template_variables: Mapping[str, str] = field(default_factory=dict)
    """Variables the template body interpolates (Twilio ``{{1}}``, ``{{2}}``, …).

    Ignored when the free-form path is taken."""


@dataclass(frozen=True)
class OutboundDecision:
    """The classification produced by :class:`SessionWindowGuard`.

    One of three states — exactly one boolean is true at a time. The
    stable 3-arity surface keeps the receiver's branching trivial and
    is what the unit tests assert on.
    """

    send_freeform: bool
    use_template: bool
    suppress: bool
    reason: str
    """Human-readable + log-friendly reason."""

    last_inbound_at: Optional[datetime] = None
    seconds_since_last_inbound: Optional[float] = None


@dataclass(frozen=True)
class OutboundResult:
    """What :class:`WhatsAppOutboundSender` returns after a send attempt."""

    decision: OutboundDecision
    twilio_sid: Optional[str]
    """Twilio MessageSid of the sent message; None when suppressed."""

    used_template: bool


# ---------------------------------------------------------------------------
# Window guard — pure function over (clock, store)
# ---------------------------------------------------------------------------


class SessionWindowGuard:
    """Decides whether an outbound is in-window, needs a template, or
    must be suppressed.

    Pure logic — no I/O beyond the injected ``SessionStore`` (which
    can itself be in-memory for tests). All datetime comparisons go
    through the injected ``Clock`` so a test can pin "now" anywhere
    on the timeline relative to the recorded last-inbound moment.
    """

    def __init__(
        self,
        *,
        store: SessionStore,
        clock: Clock = SYSTEM_CLOCK,
        window: timedelta = SESSION_WINDOW,
    ) -> None:
        if window <= timedelta(0):
            raise ValueError("session window must be positive")
        self._store = store
        self._clock = clock
        self._window = window

    async def classify(self, reply: OutboundReply) -> OutboundDecision:
        last = await self._store.last_inbound_at(
            customer_phone=reply.to_phone
        )
        now = self._clock.now()

        if last is None:
            # No prior inbound on record — the customer never opened a
            # session with us. Free-form is forbidden; only an approved
            # template (a so-called "business-initiated" message) may
            # be sent. If no template was supplied, suppress.
            if reply.template_sid:
                return OutboundDecision(
                    send_freeform=False,
                    use_template=True,
                    suppress=False,
                    reason="no_prior_inbound_template_used",
                    last_inbound_at=None,
                    seconds_since_last_inbound=None,
                )
            return OutboundDecision(
                send_freeform=False,
                use_template=False,
                suppress=True,
                reason="no_prior_inbound_no_template",
                last_inbound_at=None,
                seconds_since_last_inbound=None,
            )

        # Last-inbound timestamps from the receiver path are timezone-
        # aware (the receiver records `clock.now()` from this module);
        # defend against a legacy/naive value in the store anyway.
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)

        delta = now - last
        seconds = delta.total_seconds()
        if delta <= self._window:
            return OutboundDecision(
                send_freeform=True,
                use_template=False,
                suppress=False,
                reason="within_session_window",
                last_inbound_at=last,
                seconds_since_last_inbound=seconds,
            )

        # Window expired.
        if reply.template_sid:
            return OutboundDecision(
                send_freeform=False,
                use_template=True,
                suppress=False,
                reason="window_expired_template_used",
                last_inbound_at=last,
                seconds_since_last_inbound=seconds,
            )
        return OutboundDecision(
            send_freeform=False,
            use_template=False,
            suppress=True,
            reason="window_expired_no_template",
            last_inbound_at=last,
            seconds_since_last_inbound=seconds,
        )


# ---------------------------------------------------------------------------
# Twilio send seam
# ---------------------------------------------------------------------------


class TwilioSendClient(Protocol):
    """The narrow surface :class:`WhatsAppOutboundSender` calls.

    The Protocol carries two methods rather than one polymorphic
    ``send`` so a fake's call list trivially distinguishes free-form
    from template sends.
    """

    async def send_freeform(
        self,
        *,
        to_phone: str,
        from_phone: str,
        body_text: str,
    ) -> str:
        """Return the Twilio MessageSid of the sent message."""

    async def send_template(
        self,
        *,
        to_phone: str,
        from_phone: str,
        template_sid: str,
        template_variables: Mapping[str, str],
    ) -> str:
        ...


class InMemoryTwilioSendClient:
    """Captures every send so unit tests can assert on the call list.

    Returns a freshly-minted MessageSid (same shape Twilio uses —
    ``"SM" + 32 hex``) so callers can record it for traceability.
    """

    def __init__(self) -> None:
        self.freeform_calls: list[dict] = []
        self.template_calls: list[dict] = []

    async def send_freeform(
        self,
        *,
        to_phone: str,
        from_phone: str,
        body_text: str,
    ) -> str:
        sid = f"SM{uuid.uuid4().hex}"
        self.freeform_calls.append(
            {
                "sid": sid,
                "to_phone": to_phone,
                "from_phone": from_phone,
                "body_text": body_text,
            }
        )
        return sid

    async def send_template(
        self,
        *,
        to_phone: str,
        from_phone: str,
        template_sid: str,
        template_variables: Mapping[str, str],
    ) -> str:
        sid = f"SM{uuid.uuid4().hex}"
        self.template_calls.append(
            {
                "sid": sid,
                "to_phone": to_phone,
                "from_phone": from_phone,
                "template_sid": template_sid,
                "template_variables": dict(template_variables),
            }
        )
        return sid


class TwilioRestSendClient:  # pragma: no cover - operator-gated
    """Production send client backed by ``twilio.rest.Client``.

    Lazy-imports the Twilio SDK so unit tests can run without it
    installed. Construction takes the account SID, auth token, and
    (optionally) a `from_phone` default — pulled from
    ``TWILIO_ACCOUNT_SID`` / ``TWILIO_AUTH_TOKEN`` /
    ``TWILIO_WHATSAPP_FROM`` env vars by :func:`from_env`.
    """

    def __init__(
        self,
        *,
        account_sid: str,
        auth_token: str,
    ) -> None:
        from twilio.rest import Client  # type: ignore

        self._client = Client(account_sid, auth_token)

    @classmethod
    def from_env(cls) -> "TwilioRestSendClient":
        sid = os.environ.get("TWILIO_ACCOUNT_SID", "")
        token = os.environ.get("TWILIO_AUTH_TOKEN", "")
        if not sid or not token:
            raise RuntimeError(
                "TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN must be set "
                "before constructing the production WhatsApp send client"
            )
        return cls(account_sid=sid, auth_token=token)

    async def send_freeform(
        self,
        *,
        to_phone: str,
        from_phone: str,
        body_text: str,
    ) -> str:
        # The Twilio SDK is sync; offload to a thread so we don't block
        # the asyncio event loop for the duration of the API call.
        import asyncio

        def _send():
            return self._client.messages.create(
                from_=from_phone, to=to_phone, body=body_text
            )

        msg = await asyncio.to_thread(_send)
        return str(msg.sid)

    async def send_template(
        self,
        *,
        to_phone: str,
        from_phone: str,
        template_sid: str,
        template_variables: Mapping[str, str],
    ) -> str:
        import asyncio
        import json

        def _send():
            return self._client.messages.create(
                from_=from_phone,
                to=to_phone,
                content_sid=template_sid,
                content_variables=json.dumps(dict(template_variables)),
            )

        msg = await asyncio.to_thread(_send)
        return str(msg.sid)


# ---------------------------------------------------------------------------
# Sender — orchestrator
# ---------------------------------------------------------------------------


class WhatsAppOutboundSender:
    """Send (or suppress) a WhatsApp outbound respecting the 24h window.

    Why a class, not a free function: the same instance is reused per
    request from the response-agent worker, so we cache the
    ``TwilioSendClient`` + ``SessionWindowGuard`` bindings once at
    construction. Stateless across calls otherwise.
    """

    def __init__(
        self,
        *,
        guard: SessionWindowGuard,
        send_client: TwilioSendClient,
    ) -> None:
        self._guard = guard
        self._send = send_client

    async def send(self, reply: OutboundReply) -> OutboundResult:
        decision = await self._guard.classify(reply)

        if decision.suppress:
            logger.warning(
                "whatsapp outbound suppressed",
                extra={
                    "event": "whatsapp.outbound.suppressed",
                    "reason": decision.reason,
                    "to_phone": reply.to_phone,
                    "seconds_since_last_inbound": decision.seconds_since_last_inbound,
                },
            )
            return OutboundResult(
                decision=decision, twilio_sid=None, used_template=False
            )

        if decision.use_template:
            if not reply.template_sid:
                # Shouldn't reach here — the guard only sets
                # use_template when template_sid is present — but
                # defend anyway and convert to a suppress-plus-log.
                logger.error(
                    "whatsapp guard requested template but reply has none",
                    extra={
                        "event": "whatsapp.outbound.template_missing",
                        "reason": decision.reason,
                        "to_phone": reply.to_phone,
                    },
                )
                return OutboundResult(
                    decision=decision, twilio_sid=None, used_template=False
                )

            try:
                sid = await self._send.send_template(
                    to_phone=reply.to_phone,
                    from_phone=reply.from_phone,
                    template_sid=reply.template_sid,
                    template_variables=reply.template_variables,
                )
            except Exception as exc:
                logger.error(
                    "whatsapp template send failed",
                    extra={
                        "event": "whatsapp.outbound.send_failed",
                        "reason": decision.reason,
                        "to_phone": reply.to_phone,
                        "template_sid": reply.template_sid,
                        "error": str(exc),
                    },
                )
                raise

            logger.info(
                "whatsapp outbound template sent",
                extra={
                    "event": "whatsapp.outbound.template_used",
                    "reason": decision.reason,
                    "to_phone": reply.to_phone,
                    "from_phone": reply.from_phone,
                    "template_sid": reply.template_sid,
                    "twilio_sid": sid,
                    "seconds_since_last_inbound": decision.seconds_since_last_inbound,
                },
            )
            return OutboundResult(
                decision=decision, twilio_sid=sid, used_template=True
            )

        # Free-form path.
        try:
            sid = await self._send.send_freeform(
                to_phone=reply.to_phone,
                from_phone=reply.from_phone,
                body_text=reply.body_text,
            )
        except Exception as exc:
            logger.error(
                "whatsapp freeform send failed",
                extra={
                    "event": "whatsapp.outbound.send_failed",
                    "reason": decision.reason,
                    "to_phone": reply.to_phone,
                    "error": str(exc),
                },
            )
            raise

        logger.info(
            "whatsapp outbound sent",
            extra={
                "event": "whatsapp.outbound.sent",
                "reason": decision.reason,
                "to_phone": reply.to_phone,
                "from_phone": reply.from_phone,
                "twilio_sid": sid,
                "seconds_since_last_inbound": decision.seconds_since_last_inbound,
            },
        )
        return OutboundResult(decision=decision, twilio_sid=sid, used_template=False)
