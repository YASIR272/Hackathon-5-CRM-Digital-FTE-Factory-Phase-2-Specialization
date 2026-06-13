---
id: 040
title: T062 + T063 + T064 (WhatsApp Grafana + runbook + E2E test)
stage: green
date: 2026-05-02
surface: agent
model: claude-sonnet-4-6[1m]
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [whatsapp, grafana, runbook, e2e, chaos, twilio-sandbox, t062, t063, t064, sub-phase-5-closeout]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - observability/grafana/dashboards/channel-health.json
  - docs/runbook.md
  - tests/e2e/whatsapp/__init__.py
  - tests/e2e/whatsapp/ingest.spec.py
  - tests/e2e/whatsapp/README.md
  - specs/001-phase3-integration/tasks.md
tests:
  - "python -c 'import json; json.load(open(... channel-health.json ...))' -> OK; panels=13, version=4 (was 10 panels, version 3)"
  - "python -c 'import ast; ast.parse(open(... ingest.spec.py ...))' -> OK"
  - "pytest tests/e2e/whatsapp/ingest.spec.py --collect-only -> ModuleNotFoundError as expected (operator-gated, mirrors T054 Gmail spec)"
  - "Per-service regression sweep -> whatsapp 79+1s / gmail 82+1s / kafka-consumer 14 / dlq-handler 9 (all green, no regression)"
---

## Prompt

[US2] Sub-phase 5 closeout — T062 + T063 + T064

**Tasks**:
- T062 [US2] Grafana panel for WhatsApp inbound/outbound rate + signature-failure rate at `observability/grafana/dashboards/channel-health.json`. **Acceptance**: panels update during smoke test; signature-failure panel shows a spike when fed a tampered payload.
- T063 [US2] Sandbox onboarding runbook entry at `docs/runbook.md#whatsapp` including the join-code flow. **Acceptance**: a new tester can opt in following only the runbook.
- T064 [US2] E2E test at `tests/e2e/whatsapp/ingest.spec.py`: test phone joins sandbox → sends message → reply within 30 seconds. **Acceptance**: full loop green against staging with real Twilio Sandbox credentials. Include chaos scenario if possible.

Follow the exact high-quality patterns from:
- T053 / T042 (Grafana panels)
- T055 / T044 (Runbook)
- T054 / T043 (E2E test)

Use **PHR 040** for this batch. Stay strictly within T062–T064 scope.
Mark Sub-Phase 5 complete in the summary if all acceptance gates are met.

## Response

Implemented T062 / T063 / T064 — the closing batch of Sub-phase 5
(WhatsApp Integration M4). Patterns crib directly from the Gmail
T053/T055/T054 trio so the dashboard / runbook / E2E shapes are
identical across channels.

### T062 — Grafana panels (3 new + dashboard version bump)

`observability/grafana/dashboards/channel-health.json` — panels
10→13 (3 new), `version` 3→4. Same `${DS_PROMETHEUS}` variable +
same color/threshold conventions as T042/T053. New panels:

- **Panel 11** — `WhatsApp inbound messages/s (T062)` —
  `sum(rate(channel_messages_in_total{job="whatsapp-integration"}[5m]))`
- **Panel 12** — `WhatsApp outbound messages/s by mode (T062)` —
  `sum(rate(channel_messages_out_total{job="whatsapp-integration"}[5m])) by (mode)`
  (split by `mode ∈ {freeform, template}` so the operator sees at a
  glance whether the 24h session-window guard from T059 is forcing
  the response loop onto approved HSMs)
- **Panel 13** — `WhatsApp signature-failure rate by reason (T062)`
  (full-row, the **acceptance gate**) —
  `sum(rate(whatsapp_signature_failures_total{job="whatsapp-integration"}[5m])) by (reason)`,
  three series corresponding to the canonical `ALL_REASONS`
  vocabulary from `services/whatsapp-integration/src/signature.py`.
  Threshold colours green/orange/red at 0/0.01/0.1 ops; description
  spells out the operator response per-reason.

Dashboard description bumped to mention T062 + WhatsApp signature-
failure rate keyed by reason. Validation: `json.load` PASS,
`panels=13`, `ids=[1..13]` (no gaps).

### T063 — Runbook section

`docs/runbook.md#whatsapp` — replaces the
`<!-- TODO: filled by T064 polish -->` placeholder in the TOC and
appends a full operator-grade section after the Gmail block. Same
five-section spine as T055 Gmail:

1. **ASCII flow diagram** tracing the inbound→reply path through
   every Sub-phase 5 task (T056 → T057 → T058 → Kafka → T036 → T038
   → T059 → Twilio REST).
2. **Sandbox onboarding (5 numbered steps)** — the binary T063
   acceptance gate. A brand-new tester opts in using only what is in
   this section: get sandbox number + join code (with a 90-day
   stale-credential guardrail), save as a contact, send `join <code>`,
   verify the receiver-side `event=whatsapp.webhook.verified` log,
   confirm reply within 30 s. `stop` opt-out flow documented.
3. **Health checks (7 commands in dependency order)** — separates
   "public broken" / "backend broken" / "verifier broken" /
   "topic broken" / "consumer broken" before the on-call touches the
   response loop. Step 3 is the receiver-vocabulary integrity gate
   (asserts only the 3-reason canonical vocabulary appears in
   logs).
4. **Common failure modes (5 paths)** — `signature_mismatch` (3
   named causes incl. T061 SIGHUP reload mitigation),
   `missing_signature_header`, `empty_auth_token` (P1), outbound
   silent (3 sub-classes), sandbox auto-paused, MessageSid replay
   flood. Each path lists the canonical structured-log query +
   exact `kubectl` invocation + named guardrails ("do NOT soften
   the receiver — that turns the channel fail-open").
5. **Escalation** + **Related artefacts** (table maps every Sub-
   phase 5 surface — T056/T057/T058/T059/T060/T061 + dedup primitive
   + ingest+response consumers + Grafana panels 11-13 + this E2E
   test + this runbook section).

Every `kubectl` invocation uses `crm-staging` consistent with
T020/T040/T041; every secret path matches T061; every CLI shape
matches T039/T064.

### T064 — E2E test + chaos scenario

`tests/e2e/whatsapp/ingest.spec.py` (+ `__init__.py` + `README.md`)
— mirrors **exactly** the T054 Gmail spec shape (same env-var
prefix scheme, same `_poll_until` helper signature, same
`RUN_CHAOS=1` chaos toggle, same `.spec.py` extension so the
operator-gated test is NOT auto-collected by CI).

Module-level imports are stdlib + pytest only; `requests` is the
one third-party allowance per T054 convention. **Black-box
discipline**: reaches the staging deployment over HTTP only,
never imports anything from `services/whatsapp-integration/`.

The 30-second budget is the wall-clock SLO for the happy path:
`RESPONSE_TIMEOUT_MS = 30 * 1000`, `POLL_INTERVAL_MS = 1_000`.
Tester-phone interaction is mediated by a `whatsapp-probe`
side-car so the test is runnable on operator demand without
scheduling a human tester.

**Helpers** (each is the inverse of a specific runbook health
check at T063): `_random_phone_suffix`,
`_send_inbound_via_probe` (probe sends a real WhatsApp → Twilio
posts a real signed webhook — the ONLY way to exercise the full
T056 + T057 signature path against the real HMAC),
`_fetch_ticket_by_correlation`, `_probe_inbox_has_reply`,
`_kill_whatsapp_receiver_pod`, `_count_outbound_messages` (the
chaos exactly-once gate).

**Two specs**:
- `test_whatsapp_e2e_happy_path` — full 6-stage walk; asserts
  SID format (`SM` + 32 hex / len 34), ticket lands within 15 s,
  reply lands within **30 s** (the actual T064 acceptance
  assertion).
- `test_whatsapp_e2e_chaos_receiver_pod_kill` — skipif
  `RUN_CHAOS!=1`. Sends, immediately kills a receiver pod,
  asserts ticket+reply both land + **exactly one** outbound
  reply on the probe (the live-fire proof that T058's UUIDv5
  dedup actually works end-to-end). Budget extended to 120 s
  because pod restart + Twilio retry + response loop all have
  to fit.

`correlation_id` fixture is **function-scoped** so chaos doesn't
leak the happy-path's row into its assertions.

README documents prerequisites, runbook pointers per failure
shape, and the "why operator-gated" rationale (Twilio sandbox
rate limit + no committed token in CI secrets + `kubectl delete
pod` operator credentials).

Validation: `ast.parse` PASS; `pytest --collect-only` errors
with `ModuleNotFoundError` exactly like the T054 Gmail spec
(intentional — operator-only, not CI-auto-collected).

### Verification (regression sweep, per-service)

```
pytest services/whatsapp-integration/tests -q
  -> 79 passed, 1 skipped in 5.29s   (no regression vs PHR 039)

pytest services/gmail-integration/tests -q
  -> 82 passed, 1 skipped in 4.25s   (no regression)

pytest services/kafka-consumer/tests -q
  -> 14 passed in 0.15s              (no regression)

pytest services/dlq-handler/tests -q
  -> 9 passed in 0.17s               (no regression)
```

(Repo-wide `pytest services/` still hits the known cross-service
collection collision — workaround documented in PHRs 034/035 +
the Phase 3 progress memory note.)

### Sub-phase 5 closeout

| Task | Surface | In-process gate | Operator gate |
|------|---------|----------------|---------------|
| T056 | Webhook receiver | ✓ 6 tests | Twilio Sandbox real signed webhook |
| T057 | Signature helper | ✓ 16 tests | n/a (pure stdlib) |
| T058 | MessageSid dedup | ✓ 9 tests | Testcontainers Postgres |
| T059 | Outbound sender + 24h window | ✓ 12 tests (5×2 matrix) | Twilio Sandbox real send |
| T060 | OpenAPI contract | ✓ 11 tests (jsonschema + runtime) | Spectral CLI lint |
| T061 | ExternalSecret + SIGHUP reload | ✓ 25+1s tests (incl. e2e rotation pair) | AWS Secrets Manager rotation drill |
| T062 | Grafana panels | ✓ JSON validates / 13 panels / version 4 | Smoke-test spike on tampered payload |
| T063 | Runbook section | ✓ document is operator-ready | Paired-walkthrough sign-off |
| T064 | E2E + chaos | ✓ ast.parse + collection mirrors T054 | Real run against staging + sandbox |

**Sub-phase 5 (WhatsApp Integration M4) is functionally complete.**
Every in-process acceptance gate is green. What remains across the
nine tasks is the standard set of operator-side gates — Twilio
sandbox real signed traffic, Testcontainers Postgres for T058,
Spectral CLI for T060, AWS Secrets Manager rotation drill for T061,
the smoke-test tampered-payload spike for T062, paired walkthrough
for T063, and a real staging E2E run for T064. Per house additive
convention (PHRs 034/035/036/037/038/039), all nine checkboxes stay
`[ ]` pending that operator evidence; the rich completion notes
inline in tasks.md document what landed in-process.

### House-style invariants honoured

- Same panel-naming `(T0xx)` suffix convention as T042/T053
- Same five-section runbook spine as T055 (flow → onboarding →
  health checks → failure modes → escalation → related artefacts)
- Same env-var prefix scheme (`STAGING_*`) as T054 E2E
- Black-box E2E discipline (no imports from
  `services/whatsapp-integration/`)
- `.spec.py` extension keeps operator-gated tests out of CI
  collection (mirrors T054)
- Function-scoped `correlation_id` fixture so chaos and happy
  paths don't leak into each other
- Every `kubectl` invocation is `-n crm-staging` consistent with
  T020 / T040 / T041
- Every operator-gated checkbox stays `[ ]` per house additive
  convention; rich notes in tasks.md document what's done
