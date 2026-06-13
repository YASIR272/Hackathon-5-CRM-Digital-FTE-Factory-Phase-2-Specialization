# Gmail End‑to‑End Ingest Test

## Overview
This test validates the full Gmail ingestion pipeline in the staging environment:

```
Gmail inbox → Gmail watch (Pub/Sub push) → History fetch (checkpoint) →
Deduplication (processed_messages) → Ticket creation (Postgres) →
Outbound threaded reply (Gmail send)
```

It mirrors the production‑grade **Webform** E2E test (`tests/e2e/webform/submission.spec.ts`) and includes a chaos scenario that kills the `gmail‑ingest` pod while processing.

## Prerequisites
* Access to the **staging** cluster (`kubectl` context set to `crm-staging`).
* Environment variables (set in CI or locally):
  * `STAGING_BASE_URL` – base URL of the staging deployment (e.g. `https://staging.crm.example.com`).
  * `STAGING_NAMESPACE` – Kubernetes namespace (default `crm-staging`).
  * `STAGING_API_TOKEN` – bearer token for the internal ticket lookup endpoint.
  * `STAGING_MAILBOX_API` – URL of the mailbox‑probe service used to inject and query Gmail messages.
  * `STAGING_MAILBOX_TOKEN` – bearer token for the mailbox‑probe API.
  * `KUBECTL_BIN` – path to `kubectl` (defaults to `kubectl`).
  * `RUN_CHAOS` – set to `1` to enable the chaos test (otherwise it is skipped).

## Running the test
```bash
# Install test dependencies (Playwright, pytest, etc.) if not already present
poetry install   # or pip install -r requirements.txt

# Run the golden‑path test only
pytest tests/e2e/gmail/ingest.spec.py -k "happy_path"

# Run both tests (including chaos) – ensure RUN_CHAOS=1
export RUN_CHAOS=1
pytest tests/e2e/gmail/ingest.spec.py
```

The test will:
1. Inject a synthetic Gmail message via the mailbox‑probe API.
2. Poll the ticket service until a ticket with the generated `correlation_id` appears.
3. Verify the outbound reply contains the correct `In-Reply-To` header.
4. (Chaos only) Kill a `gmail‑ingest` pod right after injection and repeat the checks, ensuring exactly‑once processing.

## Failure handling
* If the test times out waiting for a ticket or reply, check the health‑checks in the runbook (`docs/runbook.md#gmail`).
* For pod‑kill failures, verify the consumer group lag and ensure the pod was recreated.

---

*This README is part of **PHR 037** – the corrected batch for T054/T055.*