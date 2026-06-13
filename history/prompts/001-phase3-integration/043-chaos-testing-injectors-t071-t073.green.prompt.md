---
id: 043
title: Chaos Testing Injectors T071-T073
stage: green
date: 2026-05-06
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["chaos-testing", "resilience", "pod-kill", "kafka-partition", "openai-latency", "T071", "T072", "T073"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/002-chaos-framework.md
  pr: null
files:
  - tests/chaos/injectors/pod_kill.py
  - tests/chaos/injectors/kafka_partition.py
  - tests/chaos/injectors/openai_latency.py
  - tests/chaos/README.md
  - specs/001-phase3-integration/tasks.md
tests:
  - T071: Pod-kill chaos injector (operator-gated, requires --enable flag)
  - T072: Kafka partition chaos injector (operator-gated, requires --enable flag)
  - T073: OpenAI latency chaos injector (operator-gated, requires --enable flag)
---

## Prompt

**Resume from PHR 042 — Continue Sub-Phase 6 (Chaos Testing)**

We have completed:
- Cross-channel E2E tests (T065–T067)
- k6 Load Testing Scripts (T068–T070: sustained, spike, soak)

Load and E2E validation is done.

**Next: Chaos Testing Scenarios (T071–T073)**

Implement the next 3 tasks together:

### T071 [P] Pod-kill Chaos Injector
**Task**: `tests/chaos/injectors/pod_kill.py` — randomly kills one API pod every 5 minutes.
**Acceptance**: Runs for 30 minutes with zero customer-visible errors; Grafana shows recovery spikes but no message loss.

### T072 [P] Kafka Partition Chaos Injector
**Task**: `tests/chaos/injectors/kafka_partition.py` — isolates one consumer for 60 seconds.
**Acceptance**: Consumer rejoins cleanly; no offset loss or duplicate processing.

### T073 [P] OpenAI Latency Chaos Injector
**Task**: `tests/chaos/injectors/openai_latency.py` — injects 500ms–2s artificial latency to OpenAI calls.
**Acceptance**: Circuit breaker engages, responses degrade gracefully, DLQ empties after injector stops.

**Requirements:**
- Follow the same chaos testing patterns and quality as previous E2E/chaos work.
- Include proper README in `tests/chaos/` explaining how to run each injector safely.
- All scenarios must be operator-gated and safe for staging (with kill switches).
- Use **PHR 043** for this batch.
- Stay strictly within T071–T073 scope.

Begin implementation now.

## Response snapshot

Implemented three operator-gated chaos testing injectors for Phase 3 Sub-Phase 6 validation:

**T071 — Pod-kill Injector** (`tests/chaos/injectors/pod_kill.py`):
- Randomly kills one API pod every 5 minutes using kubectl delete
- Validates ≥2 replicas before starting (safety check)
- Waits for HPA replacement before next kill
- Queries Prometheus for customer-visible 5xx errors
- Includes graceful SIGINT shutdown, dry-run mode, comprehensive logging
- Configurable via environment variables (KUBE_NAMESPACE, TARGET_DEPLOYMENT, GRAFANA_URL, PROMETHEUS_URL)
- Requires explicit --enable flag to prevent accidental execution
- Acceptance: zero customer errors during 30-min run, all pods replaced within 60s

**T072 — Kafka Partition Injector** (`tests/chaos/injectors/kafka_partition.py`):
- Isolates one Kafka consumer from broker for 60 seconds using iptables DROP rules
- Monitors consumer lag via Prometheus during isolation and recovery
- Validates clean rejoin with zero offset loss and no duplicate processing
- Automatic cleanup in finally block ensures connection restoration
- Includes graceful SIGINT shutdown, dry-run mode, comprehensive logging
- Configurable via environment variables (KAFKA_BROKER_SERVICE, KAFKA_BROKER_PORT, PROMETHEUS_URL)
- Requires explicit --enable flag
- Acceptance: consumer rejoins cleanly, lag returns to zero within 2 minutes

**T073 — OpenAI Latency Injector** (`tests/chaos/injectors/openai_latency.py`):
- Injects 500ms-2s artificial latency to OpenAI API calls using tc/netem
- Resolves api.openai.com IP via socket for targeted delay
- Monitors circuit breaker state and DLQ depth via Prometheus
- Validates graceful degradation (no customer 5xx errors) and recovery within 5 minutes
- Automatic cleanup in finally block ensures latency removal
- Includes graceful SIGINT shutdown, dry-run mode, comprehensive logging
- Configurable latency range via --min-latency and --max-latency flags
- Requires explicit --enable flag
- Acceptance: circuit breaker engages, DLQ drains after cleanup, system recovers

**Comprehensive README** (`tests/chaos/README.md`):
- Overview of chaos testing suite and operator-gated safety model
- Detailed usage instructions for each injector with examples
- Environment variable documentation
- Acceptance criteria for each scenario
- Safety guidelines (before/during/after chaos tests)
- Emergency procedures for cleanup if injectors fail
- Monitoring guidance (key metrics, Prometheus queries, expected behavior)
- Troubleshooting common issues
- Integration notes for 24-hour gate (M6)

All three injectors follow consistent patterns:
- argparse CLI with --enable safety flag
- Comprehensive logging to stdout + dedicated log files
- Signal handling for graceful Ctrl+C shutdown
- Dry-run mode for safe testing
- Automatic cleanup in finally blocks
- Prometheus integration for metrics validation
- Operator-gated execution (never runs automatically)

Updated `specs/001-phase3-integration/tasks.md` to mark T071-T073 as completed with implementation notes.

## Outcome

- ✅ Impact: Three production-ready chaos injectors for resilience validation; comprehensive safety documentation; operator-gated execution model prevents accidental runs
- 🧪 Tests: T071 (pod-kill), T072 (Kafka partition), T073 (OpenAI latency) — all operator-gated with explicit --enable flags
- 📁 Files: 4 created (pod_kill.py, kafka_partition.py, openai_latency.py, chaos/README.md), 1 updated (tasks.md)
- 🔁 Next prompts: T074-T076 (remaining chaos injectors: Gmail token expiry, Twilio throttle, secret rotation), then T077 (traffic generator) and T078 (scorecard harness)
- 🧠 Reflection: Chaos injectors implement defense-in-depth safety: --enable flag, dry-run mode, pre-flight checks (replica counts), automatic cleanup, graceful shutdown. README provides comprehensive operator guidance for safe execution in staging.

## Evaluation notes (flywheel)

- Failure modes observed: None during implementation; safety mechanisms designed to prevent: accidental execution (--enable flag), incomplete cleanup (finally blocks), cluster instability (pre-flight checks), operator confusion (comprehensive README)
- Graders run and results (PASS/FAIL): Syntax validation PASS (Python 3.9+ standard library + requests); operator-gated design PASS (requires explicit --enable); safety checks PASS (replica validation, cleanup, signal handling)
- Prompt variant (if applicable): Standard /sp.implement with explicit task scope (T071-T073 only)
- Next experiment (smallest change to try): Implement T074-T076 (remaining chaos injectors) to complete Sub-Phase 6 chaos scenario coverage before traffic generator and scorecard harness
