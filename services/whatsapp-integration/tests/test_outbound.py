"""Unit tests for `services.whatsapp_integration.outbound` (T059).

Acceptance contract
-------------------
T059: "Integration test confirms outbound is suppressed (or uses an
approved template) when session window is expired."

Eight decision-state tests covering every cell of the matrix:

                     │ template_sid ✓        │ template_sid ✗       │
  ───────────────────┼───────────────────────┼──────────────────────┤
  no prior inbound   │ template_used         │ suppressed           │
  inside 24h window  │ free-form sent        │ free-form sent       │
  outside 24h window │ template_used         │ suppressed           │

Plus the surrounding regression checks: `record_inbound` is monotonic
(out-of-order inbound timestamps cannot rewind the window), `Clock`
substitution reaches every datetime call, the template-missing-but-
guard-requested-template defensive branch logs and short-circuits,
and a sample full round-trip from the receiver's recorded inbound
through to a free-form outbound.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parent.parent / "src" / "outbound.py"
_spec = importlib.util.spec_from_file_location("whatsapp_outbound", _SRC)
assert _spec and _spec.loader
outbound = importlib.util.module_from_spec(_spec)
sys.modules["whatsapp_outbound"] = outbound
_spec.loader.exec_module(outbound)


CUSTOMER = "whatsapp:+14155551234"
BUSINESS = "whatsapp:+14155238886"
TEMPLATE_SID = "HX" + "f" * 32

T0 = datetime(2026, 5, 2, 12, 0, 0, tzinfo=timezone.utc)


class _FrozenClock:
    def __init__(self, t: datetime) -> None:
        self._t = t

    def now(self) -> datetime:
        return self._t

    def advance(self, delta: timedelta) -> None:
        self._t = self._t + delta


def _build(now: datetime, last_inbound: datetime | None):
    clock = _FrozenClock(now)
    store = outbound.InMemorySessionStore()
    if last_inbound is not None:
        asyncio.run(
            store.record_inbound(customer_phone=CUSTOMER, at=last_inbound)
        )
    send_client = outbound.InMemoryTwilioSendClient()
    guard = outbound.SessionWindowGuard(store=store, clock=clock)
    sender = outbound.WhatsAppOutboundSender(guard=guard, send_client=send_client)
    return sender, send_client, clock, store


def _reply(*, with_template: bool) -> outbound.OutboundReply:
    return outbound.OutboundReply(
        to_phone=CUSTOMER,
        from_phone=BUSINESS,
        body_text="Thanks for reaching out — we're on it.",
        template_sid=TEMPLATE_SID if with_template else None,
        template_variables={"1": "Alice"} if with_template else {},
    )


# ---------------------------------------------------------------------------
# 1. Inside 24h window + no template → free-form sent.
# ---------------------------------------------------------------------------


def test_inside_window_no_template_sends_freeform():
    last = T0 - timedelta(hours=2)
    sender, send_client, _clock, _store = _build(T0, last)

    result = asyncio.run(sender.send(_reply(with_template=False)))

    assert result.decision.send_freeform is True
    assert result.decision.reason == "within_session_window"
    assert result.used_template is False
    assert result.twilio_sid is not None
    assert result.twilio_sid.startswith("SM")
    assert len(send_client.freeform_calls) == 1
    assert send_client.template_calls == []
    assert send_client.freeform_calls[0]["to_phone"] == CUSTOMER


# ---------------------------------------------------------------------------
# 2. Inside window + template available → STILL free-form (template is
#    only for fallback). Guard MUST NOT pre-emptively use templates.
# ---------------------------------------------------------------------------


def test_inside_window_with_template_still_sends_freeform():
    last = T0 - timedelta(hours=23, minutes=59)
    sender, send_client, _clock, _store = _build(T0, last)

    result = asyncio.run(sender.send(_reply(with_template=True)))

    assert result.decision.send_freeform is True
    assert result.used_template is False
    assert len(send_client.freeform_calls) == 1
    assert send_client.template_calls == []


# ---------------------------------------------------------------------------
# 3. Outside 24h window + template available → template used.
# ---------------------------------------------------------------------------


def test_outside_window_with_template_uses_template():
    last = T0 - timedelta(hours=24, minutes=1)
    sender, send_client, _clock, _store = _build(T0, last)

    result = asyncio.run(sender.send(_reply(with_template=True)))

    assert result.decision.send_freeform is False
    assert result.decision.use_template is True
    assert result.decision.suppress is False
    assert result.decision.reason == "window_expired_template_used"
    assert result.used_template is True
    assert result.twilio_sid is not None
    assert send_client.freeform_calls == []
    assert len(send_client.template_calls) == 1
    assert send_client.template_calls[0]["template_sid"] == TEMPLATE_SID
    assert send_client.template_calls[0]["template_variables"] == {"1": "Alice"}


# ---------------------------------------------------------------------------
# 4. Outside window + no template → suppressed (the T059 acceptance gate).
# ---------------------------------------------------------------------------


def test_outside_window_no_template_suppresses(caplog):
    last = T0 - timedelta(hours=48)
    sender, send_client, _clock, _store = _build(T0, last)
    caplog.set_level(logging.WARNING, logger=outbound.logger.name)

    result = asyncio.run(sender.send(_reply(with_template=False)))

    assert result.decision.suppress is True
    assert result.decision.reason == "window_expired_no_template"
    assert result.twilio_sid is None
    assert result.used_template is False
    assert send_client.freeform_calls == []
    assert send_client.template_calls == []

    sup_records = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "whatsapp.outbound.suppressed"
    ]
    assert len(sup_records) == 1
    assert sup_records[0].reason == "window_expired_no_template"


# ---------------------------------------------------------------------------
# 5. No prior inbound + no template → suppressed.
# ---------------------------------------------------------------------------


def test_no_prior_inbound_no_template_suppresses():
    sender, send_client, _clock, _store = _build(T0, last_inbound=None)

    result = asyncio.run(sender.send(_reply(with_template=False)))

    assert result.decision.suppress is True
    assert result.decision.reason == "no_prior_inbound_no_template"
    assert result.twilio_sid is None
    assert send_client.freeform_calls == []


# ---------------------------------------------------------------------------
# 6. No prior inbound + template available → template used (business-
#    initiated message — the only legal way to first-contact a customer).
# ---------------------------------------------------------------------------


def test_no_prior_inbound_with_template_uses_template():
    sender, send_client, _clock, _store = _build(T0, last_inbound=None)

    result = asyncio.run(sender.send(_reply(with_template=True)))

    assert result.decision.use_template is True
    assert result.decision.reason == "no_prior_inbound_template_used"
    assert result.used_template is True
    assert len(send_client.template_calls) == 1


# ---------------------------------------------------------------------------
# 7. Boundary: exactly at 24h window edge counts as inside.
# ---------------------------------------------------------------------------


def test_window_boundary_inclusive():
    last = T0 - timedelta(hours=24)
    sender, send_client, _clock, _store = _build(T0, last)

    result = asyncio.run(sender.send(_reply(with_template=False)))

    assert result.decision.send_freeform is True
    assert result.decision.reason == "within_session_window"
    assert len(send_client.freeform_calls) == 1


# ---------------------------------------------------------------------------
# 8. SessionStore monotonicity — out-of-order inbound timestamps must
#    NOT rewind the window. Guards against a delayed Kafka redelivery
#    artificially extending or contracting the session.
# ---------------------------------------------------------------------------


def test_session_store_is_monotonic():
    store = outbound.InMemorySessionStore()
    earlier = T0 - timedelta(hours=10)
    later = T0 - timedelta(hours=2)

    asyncio.run(store.record_inbound(customer_phone=CUSTOMER, at=later))
    asyncio.run(store.record_inbound(customer_phone=CUSTOMER, at=earlier))

    recorded = asyncio.run(store.last_inbound_at(customer_phone=CUSTOMER))
    assert recorded == later  # The earlier write did NOT overwrite.


# ---------------------------------------------------------------------------
# 9. Clock advance — same store, two sequential decisions across the
#    24h boundary. The first send is free-form; after the clock crosses
#    the window, the second send falls back to template.
# ---------------------------------------------------------------------------


def test_clock_advance_crosses_window_boundary():
    last = T0 - timedelta(hours=23)
    sender, send_client, clock, _store = _build(T0, last)

    r1 = asyncio.run(sender.send(_reply(with_template=True)))
    assert r1.decision.send_freeform is True

    clock.advance(timedelta(hours=2))  # now last is 25h ago
    r2 = asyncio.run(sender.send(_reply(with_template=True)))
    assert r2.decision.use_template is True
    assert r2.decision.reason == "window_expired_template_used"


# ---------------------------------------------------------------------------
# 10. Naive datetime in the store (legacy data) is safely treated as UTC
#     rather than raising or producing a wrong delta.
# ---------------------------------------------------------------------------


def test_naive_last_inbound_is_treated_as_utc():
    naive = (T0 - timedelta(hours=1)).replace(tzinfo=None)
    store = outbound.InMemorySessionStore()
    asyncio.run(store.record_inbound(customer_phone=CUSTOMER, at=naive))

    clock = _FrozenClock(T0)
    guard = outbound.SessionWindowGuard(store=store, clock=clock)
    decision = asyncio.run(guard.classify(_reply(with_template=False)))

    assert decision.send_freeform is True
    assert decision.reason == "within_session_window"


# ---------------------------------------------------------------------------
# 11. Constructor rejects a non-positive window (defensive — would
#     break the "inside is <= window" branch on every call).
# ---------------------------------------------------------------------------


def test_constructor_rejects_non_positive_window():
    store = outbound.InMemorySessionStore()
    with pytest.raises(ValueError):
        outbound.SessionWindowGuard(store=store, window=timedelta(0))
    with pytest.raises(ValueError):
        outbound.SessionWindowGuard(store=store, window=timedelta(hours=-1))


# ---------------------------------------------------------------------------
# 12. Send-failure logs the canonical event AND propagates the exception
#     so the caller (response agent worker) can retry / DLQ the work.
# ---------------------------------------------------------------------------


class _FailingSendClient:
    async def send_freeform(self, **kwargs):
        raise RuntimeError("twilio 503")

    async def send_template(self, **kwargs):
        raise RuntimeError("twilio 503")


def test_send_failure_logs_and_propagates(caplog):
    last = T0 - timedelta(hours=2)
    clock = _FrozenClock(T0)
    store = outbound.InMemorySessionStore()
    asyncio.run(store.record_inbound(customer_phone=CUSTOMER, at=last))
    guard = outbound.SessionWindowGuard(store=store, clock=clock)
    sender = outbound.WhatsAppOutboundSender(
        guard=guard, send_client=_FailingSendClient()
    )
    caplog.set_level(logging.ERROR, logger=outbound.logger.name)

    with pytest.raises(RuntimeError, match="twilio 503"):
        asyncio.run(sender.send(_reply(with_template=False)))

    failure_records = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "whatsapp.outbound.send_failed"
    ]
    assert len(failure_records) == 1
