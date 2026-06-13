# Web Form E2E (T043)

Playwright suite that exercises the full web-form path against a deployed
staging environment, plus a chaos scenario that kills one ingest-consumer
pod mid-flight to prove the at-least-once + dedup contract holds.

## What it covers

1. **Golden path** — Browser loads `/support`, fills the SupportForm,
   submits via the Next.js `/api/submit` proxy → FastAPI `/api/webform`
   (T034) → Kafka `inbound.webform`. Asserts the proxy 202, the UI
   confirmation banner, the ticket row created by the ingest consumer
   (T036), and the follow-up email drafted by the response agent (T038).
2. **Chaos: ingest-consumer pod kill** — Submits a form, then immediately
   `kubectl delete pod` against one ingest-consumer replica. The HPA floor
   of 2 keeps the consumer group serving; the killed pod's partitions
   rebalance and the message is delivered to a healthy peer. The dedup
   gate (`processed_messages`, T037) absorbs any redelivery so the ticket
   appears exactly once. Gated behind `RUN_CHAOS=1` so it does not run on
   every PR.

## Required environment

| Variable                | Purpose                                                                |
| ----------------------- | ---------------------------------------------------------------------- |
| `STAGING_BASE_URL`      | e.g. `https://staging.crm.example.com` — root of the public hostname.  |
| `STAGING_NAMESPACE`     | K8s namespace (default: `crm-staging`).                                |
| `STAGING_API_TOKEN`     | Bearer for the staging-only `/api/internal/tickets/by-message/...` lookup. |
| `STAGING_MAILBOX_API`   | URL of the synthetic mailbox probe (e2e-only inbox lister).            |
| `STAGING_MAILBOX_TOKEN` | Bearer for the mailbox probe.                                          |
| `KUBECTL_BIN`           | Override `kubectl` path (default: `kubectl`).                          |
| `RUN_CHAOS`             | Set to `1` to enable the pod-kill scenario.                            |

## Running locally

```bash
cd tests/e2e/webform
npm install
npx playwright install chromium
STAGING_BASE_URL=https://staging.crm.example.com \
STAGING_API_TOKEN=...                            \
STAGING_MAILBOX_API=https://mailbox-probe.example.com \
STAGING_MAILBOX_TOKEN=...                        \
npx playwright test
```

To include the chaos scenario:

```bash
RUN_CHAOS=1 npx playwright test
```

## Acceptance gate

Per `tasks.md` T043:

> Run against staging succeeds; a staged pod-kill of the ingest consumer
> mid-run still completes without message loss.

The chaos test in this suite is the binary gate for that acceptance line.
