# WhatsApp End-to-End Ingest Test (T064)

## Overview

This test validates the full WhatsApp ingestion + reply pipeline in the
staging environment:

```
Tester phone (probe) → WhatsApp app → Twilio sandbox →
  POST /whatsapp/webhook (T056 + T057 + T058) →
    Kafka inbound.whatsapp → ingest-consumer (T036) →
      ticket + interaction (Postgres) →
        response-consumer (T038) → outbound.whatsapp →
          outbound sender (T059, 24h session window guard) →
            Twilio REST → tester phone (reply visible in WhatsApp ≤ 30s)
```

It mirrors the production-grade Gmail E2E test at
`tests/e2e/gmail/ingest.spec.py` (T054) and the Webform E2E test at
`tests/e2e/webform/submission.spec.ts` (T043). It includes a chaos
scenario that kills the `whatsapp-integration` pod between inbound
landing and reply going out, proving the at-least-once redelivery +
MessageSid dedup guarantee (T058) holds.

## Acceptance contract

> **T064**: test phone joins sandbox → sends message → reply within 30 seconds.

The 30-second budget is the wall-clock SLO for the **happy path**. The
chaos test is graded on "exactly-once completion", not the 30-second
SLO.

## Prerequisites

- Access to the **staging** cluster (`kubectl` context set to
  `crm-staging`).
- The `whatsapp-probe` side-car must be deployed in the cluster and
  paired with a Twilio Sandbox tester phone. The probe owns the
  outbound-injection + inbound-observation surface so the test does
  not require a human tester in the loop. Sandbox onboarding for a
  human tester is documented at `docs/runbook.md#whatsapp` (T063).
- Environment variables (set in CI or locally — defaults are
  intentionally non-functional so a missing var fails loud):
  - `STAGING_BASE_URL` — base URL of the staging deployment
    (e.g. `https://staging.crm.example.com`).
  - `STAGING_NAMESPACE` — Kubernetes namespace (default `crm-staging`).
  - `STAGING_API_TOKEN` — bearer token for the internal ticket lookup
    endpoint (`GET /api/internal/tickets/by-correlation/{id}`).
  - `STAGING_WHATSAPP_PROBE_API` — URL of the whatsapp-probe service.
  - `STAGING_WHATSAPP_PROBE_TOKEN` — bearer token for the probe API.
  - `STAGING_TWILIO_SANDBOX_NUMBER` — sandbox-paired phone the probe
    sends from (current value lives in the password manager under
    `crm-phase3 / twilio / sandbox`).
  - `KUBECTL_BIN` — path to `kubectl` (defaults to `kubectl`).
  - `RUN_CHAOS` — set to `1` to enable the chaos test (otherwise it is
    skipped).

## Running the test

```bash
# Install test dependencies if not already present
pip install -r requirements.txt   # pytest + requests

# Run the golden-path test only (acceptance gate for T064)
pytest tests/e2e/whatsapp/ingest.spec.py -k happy_path

# Run both tests (including chaos)
export RUN_CHAOS=1
pytest tests/e2e/whatsapp/ingest.spec.py
```

## What the test does

1. **happy_path**: probe sends a real WhatsApp message into the
   sandbox; Twilio posts a signed webhook; receiver verifies (T057),
   dedup-claims (T058), publishes to Kafka; ingest-consumer creates
   the ticket; response-consumer drafts a reply; outbound sender
   classifies `within_session_window` and calls Twilio `send_freeform`
   (T059); Twilio delivers to the probe's phone. Test asserts the
   reply lands within **30 seconds** end-to-end.
2. **chaos_receiver_pod_kill** (`RUN_CHAOS=1`): same flow but kills a
   `whatsapp-integration` pod immediately after the probe sends, so
   Twilio retries the webhook against a different (or newly
   scheduled) pod. Test asserts (a) the ticket still appears, (b) the
   reply still lands, (c) **exactly one** outbound reply hits the
   probe inbox — duplicates here would be a regression in T058 or
   T038's response-side dedup.

## Failure handling

- If the test times out waiting for the ticket, the failure is
  **upstream** of the response loop. Run the runbook health checks at
  `docs/runbook.md#whatsapp` steps 1–5.
- If the test times out waiting for the reply but the ticket landed,
  the failure is in the **response loop**. See `docs/runbook.md#whatsapp`
  → "Outbound silent" failure mode.
- If the chaos test fails the exactly-once assertion (`reply_count !=
  1`), the dedup primitive (T058) or the response-side dedup (T038's
  `response_dedup_key`) regressed. Do **not** soften the assertion;
  fix the dedup.
- If the test fails with a 403 + `signature_mismatch`, an auth-token
  rotation is in flight. See `docs/runbook.md#whatsapp` → "Signature
  mismatch" failure mode (T061 SIGHUP reload path).

## Why this is operator-gated

Every assertion in this test crosses a real wire: a real Twilio
sandbox, a real ingress, a real Postgres write. Running it from CI on
every PR would burn the Twilio sandbox rate limit (sandboxes are
capped at ~ 15 msg/s, shared across all testers on the account) and
would require committing the sandbox auth token + paired phone number
into CI secrets (the test should not be the trigger for token
rotation if those leak). Operator-gated runs satisfy the acceptance
gate without those drawbacks. Chaos additionally requires `kubectl
delete pod` against the staging cluster, which is gated behind
operator credentials.

---

*This README is part of **PHR 040** — the WhatsApp Sub-phase 5 closeout
(T062 + T063 + T064).*
