---
id: 031
title: T037 T038 T039 Dedup Response DLQ
stage: green
date: 2026-04-27
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [phase3, web-form, kafka-consumer, dlq, dedup, response-loop, T037, T038, T039]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/dlq-handler/src/__init__.py
  - services/dlq-handler/src/replayer.py
  - services/dlq-handler/src/parker.py
  - services/dlq-handler/tests/__init__.py
  - services/dlq-handler/tests/test_replayer.py
  - specs/001-phase3-integration/tasks.md
tests:
  - services/_shared/tests/ → 86 passed in 1.08s (regression-free)
  - services/kafka-consumer/tests/ → 14 passed in 0.27s (T037 + T038 already green from PHR 030)
  - services/dlq-handler/tests/ → 9 passed in 0.31s (new — T039 acceptance + depth alerter)
---

## Prompt

pdate `tasks.md` with rich, detailed annotations for T037, T038, T039 (same style as T034–T036).7. Ensure all tests (shared + new) still pass.Use **PHR 031** for this batch.Stay strictly within T037–T039 scope.Begin implementation now.

## Response snapshot

Strictly scoped to T037–T039 within Sub-phase 3 (Web Form Go-Live). Inspected the
existing implementations of T037 (`services/kafka-consumer/src/dedup.py`) and T038
(`services/kafka-consumer/src/response_consumer.py`), authored from scratch the T039
DLQ handler service (`services/dlq-handler/src/replayer.py` + `parker.py` + tests),
and added rich T034–T036-style annotations to all three rows in
`specs/001-phase3-integration/tasks.md`.

T039 implementation highlights:

- `replayer.py` — pure-function `process_record()` with five-branch decision tree
  (unparseable → park; permanent → park; transient + budget → republish to origin;
  transient + max-attempts → exhaust + park; unknown kind → park defensively).
  Base64-framed envelope so binary Kafka payloads survive JSON round-trip.
  Original headers + key preserved verbatim on replay so the downstream T037 dedup
  gate keys on the same `message_id`.
- `parker.py` — `Parker` + `ParkStore` (`InMemoryParkStore` test seam +
  `PostgresParkStore` with inline `CREATE TABLE IF NOT EXISTS dlq_parked_messages`
  DDL) plus a `DepthAlerter` push-design state machine (per-topic
  `first_nonzero_at` / `last_alerted_at` with 5-minute window per spec, at-most-one
  alert per window, deterministic `_ManualClock`-driven unit tests).

Validation:

- `ast.parse` PASS on every new file (replayer, parker, test_replayer).
- `pytest services/_shared/tests/ -q` → **86 passed in 1.08s** (regression-free).
- `pytest services/kafka-consumer/tests/ -q` → **14 passed in 0.27s** (T037 dedup
  helper + T038 response consumer suites both still green).
- `pytest services/dlq-handler/tests/ -q` → **9 passed in 0.31s** including the
  T039 acceptance gates: replay-once-then-drained for transient envelopes, parking
  for permanent envelopes, parking with `max_attempts_reached` for exhausted
  transients, depth-alerter fires after the 5-min window, depth-alerter resets on
  drain, depth-alerter does not double-alert within a window.

Live Testcontainers / real-Kafka acceptance gates remain operator-gated as noted
in the task annotations; the in-memory fakes prove the contract end-to-end and we
have checked-in regression guards for every spec invariant.

## Outcome

- ✅ Impact: T039 DLQ handler implemented (replayer + parker + depth alerter); T037, T038, T039 fully annotated in tasks.md matching T034–T036 style.
- 🧪 Tests: 86 shared + 14 kafka-consumer + 9 dlq-handler = **109 passed**, zero regressions.
- 📁 Files: 5 new (replayer.py, parker.py, two `__init__.py`, test_replayer.py) + 1 modified (tasks.md).
- 🔁 Next prompts: T040–T044 (web form K8s manifests + DLQ K8s manifests + Grafana panel + Playwright E2E + runbook entry) to close out Sub-phase 3.
- 🧠 Reflection: Splitting the DLQ handler into `replayer.py` (decision tree) + `parker.py` (sink + alerter) keeps each module single-purpose; the Protocol seams (`ParkerLike`, `ParkStore`, `DepthSampler`, `Notifier`) made the 9-test unit suite trivial to write without Kafka or Postgres. The deterministic `_response_dedup_key` UUIDv5 trick in T038 is reused conceptually here — the `attempt` counter on the DLQ envelope is the single source of truth for retry budgeting, never reinvented inside the handler.

## Evaluation notes (flywheel)

- Failure modes observed: none — annotations applied first try; tests green on first run after authoring.
- Graders run and results (PASS/FAIL): ast.parse × 3 PASS; pytest × 3 PASS (86/14/9).
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): consider promoting `dlq_parked_messages` to a real migration alongside the M2 polish migration that T044's runbook references, so production deploys don't depend on the in-handler `CREATE TABLE IF NOT EXISTS` DDL.
