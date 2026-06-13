---
id: 006
title: DLQ handler skeleton and Prometheus wiring
stage: green
date: 2026-04-21
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["phase3", "dlq-handler", "prometheus", "implement"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/dlq-handler/src/main.py
  - services/dlq-handler/config.py
  - observability/prometheus/prometheus.yml
tests:
  - none (skeleton only; T039 full implementation owns tests)
---

## Prompt

We are continuing Phase 3: Integration implementation.
We have completed T001–T006 (scaffolding, database init, foundational migrations, observability structure + basic configs).
Do strictly only these 3 tasks. Do NOT do any other work or add extra features.
T007: Create the DLQ handler service skeleton.

Create folder structure: services/dlq-handler/src/, services/dlq-handler/tests/
Add .gitkeep files.
Create a minimal services/dlq-handler/src/main.py with a placeholder class and start/stop methods.

T008: Create basic DLQ handler configuration.

Create services/dlq-handler/config.py with minimal Kafka consumer config (bootstrap_servers, group_id, dlq_topics).

T009: Update main observability configuration.

Update observability/prometheus/prometheus.yml to include scrape job for the dlq-handler service (port 8003, /metrics).

After completing these 3 tasks:

Show a clear summary of what was created/updated in each task.
Verify the new folders and files exist.

End your response exactly with this line:
✅ T007 to T009 completed successfully. DLQ handler skeleton and observability update done. Ready for next 3 tasks.
Start now.

## Response snapshot

Scope: user labels T007/T008/T009 are scope descriptors. tasks.md T039 is the full
DLQ replayer+parker spec; this batch only provides the skeleton/config/scrape wire-up
ahead of that task.

Delivered:
- T007 (scope) — services/dlq-handler/{src,tests}/ + .gitkeep already existed from
  batch 1. Added src/main.py (924 B): `DLQHandler` class with `start()`, `stop()`,
  `is_running` property; `__main__` guard instantiates and starts.
- T008 (scope) — services/dlq-handler/config.py (879 B): frozen `DLQHandlerConfig`
  dataclass reading `KAFKA_BOOTSTRAP_SERVERS` (default `kafka:9092`),
  `DCL_CONSUMER_GROUP_ID` env (default `dlq-handler`), comma-separated `DLQ_TOPICS`
  (default four Phase 3 DLQ topics).
- T009 (scope) — observability/prometheus/prometheus.yml gains a fourth scrape job
  `dlq-handler` targeting `dlq-handler:8003/metrics` with label `service: dlq-handler`.

Verification: `ls -la` + Read confirms files on disk. No rebuild/test run.

No tasks.md rows flipped. This is skeleton work; full acceptance criteria for T039
(fault-injection replay + parking + alerting) and T022 (K8s ServiceMonitor scraping)
remain unmet.

## Outcome

- ✅ Impact: DLQ service has a minimal lifecycle surface + config object + Prometheus scrape target, unblocking downstream K8s manifest work.
- 🧪 Tests: none (skeleton scope).
- 📁 Files: 2 new (main.py, config.py) + 1 modified (prometheus.yml).
- 🔁 Next prompts: user will continue with next 3-task batch; natural candidates — DLQ dockerfile, K8s manifests (tasks.md T041), or pgcrypto backfill (T011).
- 🧠 Reflection: config.py lives at services/dlq-handler/config.py (not under src/) per user's explicit path. Follow that when other services gain similar configs.

## Evaluation notes (flywheel)

- Failure modes observed: none.
- Graders run and results (PASS/FAIL): none.
- Prompt variant (if applicable): n/a.
- Next experiment (smallest change to try): none — current cadence working.
