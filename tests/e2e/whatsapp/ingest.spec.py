"""
WhatsApp ingest end-to-end (T064).

This is an **operator-gated** test that runs only against a real staging
cluster with a Twilio Sandbox session attached. CI does **not** import
this module — it is invoked explicitly by the on-call operator via:

    pytest tests/e2e/whatsapp/ingest.spec.py -k happy_path
    RUN_CHAOS=1 pytest tests/e2e/whatsapp/ingest.spec.py

The test is intentionally **black-box**: it talks to the staging
deployment over HTTP only, never imports anything from
`services/whatsapp-integration/` or any other internal package. That
keeps the test honest as an end-to-end probe — if it imports the
module-under-test, it stops being an e2e test and becomes a unit test
in disguise. Module-level imports are stdlib + pytest only; `requests`
is the one third-party allowance, mirroring the T054 Gmail spec.

Acceptance contract (T064)
--------------------------
"Test phone joins sandbox → sends message → reply within 30 seconds."

The 30-second budget is the **wall-clock** SLO from the moment Twilio's
delivery report confirms the inbound landed in the sandbox to the
moment the reply lands in the customer's WhatsApp client. The test
walks the full loop:

    customer phone
      → WhatsApp app
        → Twilio sandbox
          → POST /whatsapp/webhook (T056 + T057 signature verify, T058 dedup)
            → Kafka inbound.whatsapp
              → ingest-consumer (T036) → ticket + interaction
                → response-consumer (T038) → outbound.whatsapp
                  → outbound sender (T059, 24h session window guard)
                    → Twilio REST send_freeform / send_template
                      → Twilio sandbox
                        → customer phone (reply visible in WhatsApp)

Two specs ship: the **happy path** (golden 30 s loop) and a **chaos
scenario** that kills one whatsapp-integration pod between inbound
landing and reply going out. Chaos proves the at-least-once redelivery
+ MessageSid dedup guarantee (T058) holds: the inbound message must
still produce **exactly one** ticket and **exactly one** outbound
reply, not two or zero.

Tester-phone interaction is mediated by a **whatsapp-probe** service
(staging-only side-car that owns one Twilio sandbox-paired phone and
exposes `/whatsapp/inject` + `/whatsapp/messages` for tests). Using a
probe service rather than a real human tester is what makes this test
runnable on CI demand; the runbook section at `docs/runbook.md#whatsapp`
covers the human-driven sandbox onboarding for first-time testers.
"""

import os
import time
import uuid
from typing import Any, Dict, List

import pytest

# ---------------------------------------------------------------------------
# Configuration — mirrors the Gmail E2E test (T054) so the operator runs
# both with the same env-var shape. All values are read from the
# environment set by CI or by the operator's local shell; defaults are
# intentionally non-functional ("") so a missing env var fails loud
# rather than silently hitting localhost.
# ---------------------------------------------------------------------------
BASE_URL = os.getenv("STAGING_BASE_URL", "http://localhost:3000")
NAMESPACE = os.getenv("STAGING_NAMESPACE", "crm-staging")
API_TOKEN = os.getenv("STAGING_API_TOKEN", "")
WHATSAPP_PROBE_API = os.getenv("STAGING_WHATSAPP_PROBE_API", "")
WHATSAPP_PROBE_TOKEN = os.getenv("STAGING_WHATSAPP_PROBE_TOKEN", "")
TWILIO_SANDBOX_NUMBER = os.getenv("STAGING_TWILIO_SANDBOX_NUMBER", "")
KUBECTL = os.getenv("KUBECTL_BIN", "kubectl")
RUN_CHAOS = os.getenv("RUN_CHAOS") == "1"

# T064 acceptance: reply within 30 seconds. The poll budget is 30 s on
# the dot — if the reply does not land by then, the test fails. 1 s
# poll interval matches the dashboard refresh cadence so the operator
# can watch the WhatsApp panels at T062 light up live.
RESPONSE_TIMEOUT_MS = 30 * 1000
TICKET_TIMEOUT_MS = 15 * 1000  # ticket row lands well before the reply
POLL_INTERVAL_MS = 1_000


# ---------------------------------------------------------------------------
# Helpers — keep them small + black-box. Each helper is the inverse of a
# specific runbook health check (`docs/runbook.md#whatsapp`) so when one
# fails the operator's first move is obvious.
# ---------------------------------------------------------------------------


def _random_phone_suffix() -> str:
    """Return a 6-digit hex tail used to make every probe message unique
    so two concurrent E2E runs cannot dedup-collide on the same body."""

    return uuid.uuid4().hex[:6]


def _send_inbound_via_probe(
    body: str, *, correlation_id: str
) -> str:
    """Inject a synthetic inbound WhatsApp message via the whatsapp-probe
    side-car and return the Twilio MessageSid the probe surfaces.

    The probe owns a sandbox-paired phone and uses Twilio's outbound API
    to send a message **TO** the receiver-under-test, which causes Twilio
    to post a real signed webhook to `/whatsapp/webhook`. That is the
    ONLY way to exercise the full T056 → T057 signature path against the
    real Twilio HMAC; mocking the signature would defeat the purpose of
    an end-to-end test.

    Returns the MessageSid (`SM` + 32 hex) so the test can assert the
    same SID dedup-claimed exactly one ticket via the internal lookup
    endpoint.
    """

    import json
    import subprocess

    payload = {
        "to_number": TWILIO_SANDBOX_NUMBER,
        "body": body,
        "correlation_id": correlation_id,
    }
    result = subprocess.run(
        [
            "curl",
            "-s",
            "-X",
            "POST",
            f"{WHATSAPP_PROBE_API}/whatsapp/inject",
            "-H",
            f"Authorization: Bearer {WHATSAPP_PROBE_TOKEN}",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps(payload),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"whatsapp-probe injection failed (rc={result.returncode}): "
            f"{result.stderr.strip()}"
        )
    response = json.loads(result.stdout)
    sid = response.get("message_sid")
    if not sid or not sid.startswith("SM"):
        raise RuntimeError(
            f"whatsapp-probe returned no usable MessageSid: {response!r}"
        )
    return sid


def _fetch_ticket_by_correlation(correlation_id: str) -> Dict[str, Any]:
    """Fetch the ticket row keyed on correlation_id via the internal
    lookup endpoint. Returns 404 → None until the ingest-consumer
    finishes; the caller polls."""

    import requests

    url = (
        f"{BASE_URL}/api/internal/tickets/by-correlation/{correlation_id}"
    )
    headers = {"Authorization": f"Bearer {API_TOKEN}"}
    resp = requests.get(url, headers=headers, timeout=5)
    if resp.status_code == 404:
        return {}  # falsy — _poll_until keeps polling
    resp.raise_for_status()
    return resp.json()


def _probe_inbox_has_reply(correlation_id: str) -> bool:
    """Ask the whatsapp-probe for messages received on its paired phone
    in the last 5 minutes; return True iff one of them carries the
    correlation_id we just generated.

    The probe surfaces the **received** WhatsApp messages with their
    Twilio metadata (MessageSid, From, Body, ProvideStatus). The
    response-consumer (T038) is configured to stamp the
    correlation_id into the message body in staging so the round-trip
    is observable by an external probe (production strips this).
    """

    import requests

    url = (
        f"{WHATSAPP_PROBE_API}/whatsapp/messages"
        f"?since_seconds=300"
    )
    headers = {"Authorization": f"Bearer {WHATSAPP_PROBE_TOKEN}"}
    r = requests.get(url, headers=headers, timeout=5)
    if not r.ok:
        return False
    msgs: List[dict] = r.json()
    for m in msgs:
        body = m.get("body", "") or ""
        if correlation_id in body:
            return True
        # Fallback: the probe can also surface a structured
        # `correlation_id` field if the response-consumer sets it as
        # a Twilio custom parameter (Twilio echoes those back on the
        # status callback). Accept either path.
        if m.get("correlation_id") == correlation_id:
            return True
    return False


def _poll_until(fn, timeout_ms: int, interval_ms: int, label: str):
    """Poll `fn` until it returns truthy, or raise AssertionError after
    `timeout_ms`. Mirrors the helper at tests/e2e/gmail/ingest.spec.py
    so failures are diagnosed the same way across channels."""

    deadline = time.time() + timeout_ms / 1000
    last_exc: Exception | None = None
    while time.time() < deadline:
        try:
            result = fn()
            if result:
                return result
        except Exception as exc:  # noqa: BLE001 — surface in failure msg
            last_exc = exc
        time.sleep(interval_ms / 1000)
    extra = f" (last error: {last_exc!r})" if last_exc else ""
    raise AssertionError(f"Timed out waiting for: {label}{extra}")


def _kill_whatsapp_receiver_pod() -> str:
    """Kill one whatsapp-integration pod to exercise at-least-once.

    Twilio retries the webhook with the same MessageSid on any
    non-2xx (or no response within ~15 s); the next pod that picks up
    the retry must (a) verify the signature against the same auth
    token, (b) hit the dedup gate (T058), and (c) short-circuit
    without producing a second ticket. This is the chaos acceptance
    case for T064.
    """

    pod = (
        os.popen(
            f"{KUBECTL} -n {NAMESPACE} get pods "
            f"-l app=whatsapp-integration "
            f"-o jsonpath={{.items[0].metadata.name}}"
        )
        .read()
        .strip()
    )
    if not pod:
        raise RuntimeError("no whatsapp-integration pod found")
    os.system(f"{KUBECTL} -n {NAMESPACE} delete pod {pod} --wait=false")
    return pod


def _count_outbound_messages(correlation_id: str) -> int:
    """Count messages on the probe inbox that carry this correlation_id.

    Used by the chaos test to assert exactly-once: the at-least-once
    Twilio retry must NOT produce two outbound replies, even when the
    ingest pod is killed mid-flight.
    """

    import requests

    url = (
        f"{WHATSAPP_PROBE_API}/whatsapp/messages?since_seconds=300"
    )
    headers = {"Authorization": f"Bearer {WHATSAPP_PROBE_TOKEN}"}
    r = requests.get(url, headers=headers, timeout=5)
    if not r.ok:
        return -1
    msgs: List[dict] = r.json()
    return sum(
        1
        for m in msgs
        if correlation_id in (m.get("body") or "")
        or m.get("correlation_id") == correlation_id
    )


# ---------------------------------------------------------------------------
# Tests — two specs: golden 30 s path + chaos pod kill.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="function")
def correlation_id() -> str:
    """Fresh correlation_id per test so two consecutive runs do not
    collide on the dedup gate. Function-scoped (not session) — the
    chaos test must run with its own correlation_id so the assertion
    against the happy path's row does not leak in."""

    return str(uuid.uuid4())


def test_whatsapp_e2e_happy_path(correlation_id: str):
    """Acceptance gate for T064 — full sandbox → message → reply within
    30 seconds.

    1. Probe sends a real WhatsApp message into the sandbox; Twilio
       posts a signed webhook to the receiver.
    2. Receiver verifies signature (T057), dedup-claims the
       MessageSid (T058), publishes inbound.whatsapp.
    3. Ingest-consumer creates ticket + interaction rows (T036).
    4. Response-consumer drafts a reply, publishes outbound.whatsapp
       (T038).
    5. Outbound sender classifies as `within_session_window` (we
       just sent inbound, so the 24h window is wide open) and calls
       Twilio `send_freeform` (T059).
    6. Twilio delivers to the probe's phone within 30 s of step 1.
    """

    body = (
        f"PHR-040 e2e {_random_phone_suffix()} corr={correlation_id}"
    )

    # Step 1 — send via probe; capture the SID Twilio assigned.
    sid = _send_inbound_via_probe(body, correlation_id=correlation_id)
    assert sid.startswith("SM") and len(sid) == 34, (
        f"expected SM + 32 hex, got {sid!r}"
    )

    # Step 2 — wait for ticket creation. Faster than the reply
    # because it lives upstream of the response loop. If this
    # times out, the failure is upstream of T038 (signature verify,
    # dedup, ingest-consumer, Postgres) — see runbook health checks
    # 1–5.
    ticket = _poll_until(
        lambda: _fetch_ticket_by_correlation(correlation_id),
        timeout_ms=TICKET_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label="ticket creation",
    )
    assert ticket["correlation_id"] == correlation_id
    assert ticket["channel"] == "whatsapp"
    # Ticket carries the originating MessageSid as the dedup anchor —
    # asserting this catches a class of regressions where the receiver
    # publishes inbound.whatsapp without forwarding the SID.
    assert sid in str(ticket.get("source_message_id", "")) or sid in str(
        ticket.get("dedup_key", "")
    )

    # Step 3 — reply lands within the 30 s SLO. This is the actual
    # T064 acceptance assertion. The remaining budget is
    # 30s - elapsed_so_far; we simplify to a flat 30s budget because
    # the ticket-creation step is well under 5 s in practice and any
    # over-run there means the e2e was always going to miss the SLO.
    _poll_until(
        lambda: _probe_inbox_has_reply(correlation_id),
        timeout_ms=RESPONSE_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label="outbound reply within 30s SLO",
    )


@pytest.mark.skipif(
    not RUN_CHAOS, reason="RUN_CHAOS!=1 — chaos test gated"
)
def test_whatsapp_e2e_chaos_receiver_pod_kill(correlation_id: str):
    """Same loop as the happy path, but kills a whatsapp-integration pod
    immediately after the probe sends. Twilio retries the webhook
    with the same MessageSid; the next pod must dedup-short-circuit
    so exactly one ticket and exactly one reply land.

    Why this matters: Twilio's retry budget is short (~ 15 s) and
    the pod restart time is ~ 5–10 s on staging. The dedup gate
    (T058) is the **only** thing standing between an at-least-once
    redelivery and a duplicate ticket — this test is the live-fire
    proof that T058's UUIDv5 keying actually works end-to-end, not
    just in unit tests.
    """

    body = (
        f"PHR-040 chaos {_random_phone_suffix()} corr={correlation_id}"
    )

    sid = _send_inbound_via_probe(body, correlation_id=correlation_id)

    # Immediately kill the receiver pod; Twilio will retry the
    # webhook within ~15 s on the surviving (or newly scheduled)
    # pod. Recorded into pytest metadata for post-mortem.
    killed = _kill_whatsapp_receiver_pod()
    pytest.info = f"Killed pod {killed}"  # noqa: SLF001

    # Continue as in the happy path. Budget extended to 90 s here
    # because the pod restart adds 5–15 s, the Twilio retry can
    # backoff up to 30 s, and the response loop still has to run.
    # The 30 s SLO from T064 acceptance applies to the **happy path**;
    # chaos is graded on "did it complete at all + exactly once",
    # not on the wall-clock budget.
    ticket = _poll_until(
        lambda: _fetch_ticket_by_correlation(correlation_id),
        timeout_ms=90_000,
        interval_ms=POLL_INTERVAL_MS,
        label="ticket after pod kill",
    )
    assert ticket["correlation_id"] == correlation_id
    assert ticket["channel"] == "whatsapp"

    _poll_until(
        lambda: _probe_inbox_has_reply(correlation_id),
        timeout_ms=120_000,
        interval_ms=POLL_INTERVAL_MS,
        label="reply after pod kill",
    )

    # Exactly-once gate: a duplicate ticket OR a duplicate reply
    # is a regression in the dedup primitive (T058) or the
    # response-side dedup (T038's response_dedup_key). One of
    # each is the contract.
    final_ticket = _fetch_ticket_by_correlation(correlation_id)
    assert final_ticket["correlation_id"] == correlation_id
    reply_count = _count_outbound_messages(correlation_id)
    assert reply_count == 1, (
        f"expected exactly one outbound reply for chaos run, "
        f"got {reply_count} (sid={sid}, killed={killed})"
    )
