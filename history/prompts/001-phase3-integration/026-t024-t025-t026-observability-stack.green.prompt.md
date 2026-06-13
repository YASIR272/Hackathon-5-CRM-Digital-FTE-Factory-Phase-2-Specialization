---
id: 026
title: T024 T025 T026 observability stack
stage: green
date: 2026-04-26
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["observability", "loki", "tempo", "opentelemetry", "correlation-id", "phase3", "sub-phase-2"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/002-chaos-framework.md
  pr: null
files:
  - observability/loki/values-staging.yaml
  - observability/loki/promtail-values.yaml
  - observability/loki/datasource.yaml
  - observability/loki/README.md
  - observability/tempo/values-staging.yaml
  - observability/tempo/datasource.yaml
  - observability/tempo/README.md
  - services/_shared/otel/__init__.py
  - services/_shared/otel/bootstrap.py
  - services/_shared/otel/instrument.py
  - services/_shared/otel/README.md
  - services/_shared/tests/test_otel_bootstrap.py
  - services/_shared/tests/test_otel_instrument.py
  - services/api/main.py
  - services/api/requirements.txt
  - services/kafka-consumer/main.py
  - specs/001-phase3-integration/tasks.md
tests:
  - services/_shared/tests/test_otel_bootstrap.py (12 cases — settings, correlation-id round-trip, idempotency)
  - services/_shared/tests/test_otel_instrument.py (10 cases — traced_tool sync+async, log filter, instrument_* graceful degrade)
  - Full shared suite re-run — 86 passed in 4.84s (21 redactor + 26 resolver + 11 audit + 7 resolver-audit + 12 OTel bootstrap + 9 OTel instrument)
---

## Prompt

```text
entation now.
```

(Continuation of /sp.implement after batch-scope clarification: user selected "T024 + T025 + T026 (full obs stack)" — Loki+Promtail, Tempo, AND OpenTelemetry SDK wiring across all 5 services.)

## Response snapshot

Implemented Sub-Phase 2 observability stack closeout — three tasks in a single batch.

**T024 — Loki + Promtail (`observability/loki/`):**

- `values-staging.yaml`: grafana/loki SingleBinary mode in `monitoring`, filesystem storage, 14-day retention (covers 24h chaos run + 13d post-mortem), 50 GiB PVC (~25× headroom over the 24h × 1000 msg/min × 1.5 KiB volume), bundled Promtail subchart explicitly disabled, ServiceMonitor labelled `release: prometheus` for T022 selector pickup.
- `promtail-values.yaml`: DaemonSet with broad tolerations so control-plane pods are scraped too, pipeline = `cri → json → labels(level, service, correlation_id) → timestamp`. Exactly three indexed labels by design — anything else stays in the line body (cardinality discipline). Push target `http://loki.monitoring.svc.cluster.local:3100/loki/api/v1/push`.
- `datasource.yaml`: Grafana datasource provisioning fragment. `derivedFields` regex `"correlation_id"\s*:\s*"([0-9a-f-]{36})"` deep-links to Tempo datasource UID `tempo` (pre-wires the T025 connection).
- `README.md`: install runbook (helm install grafana/loki + grafana/promtail), end-to-end smoke (uuidgen → kubectl exec emit JSON line → `curl loki/loki/api/v1/query_range`), 5-row troubleshooting table, explicit "Promtail does NOT re-redact, T012 PIIRedactor is single source" PII contract.
- `yaml.safe_load_all` parses 3/3 files clean.

**T025 — Tempo (`observability/tempo/`):**

- `values-staging.yaml`: grafana/tempo single-binary mode in `monitoring`, OTLP receivers on 4317/gRPC + 4318/HTTP, 7-day retention on a 30 GiB PVC (Tempo blocks > Loki streams; 14d would push past staging budget). metrics-generator emits service-graph + span-metrics into Prometheus via remote-write to `prometheus-kube-prometheus-prometheus.monitoring.svc:9090/api/v1/write`. ServiceMonitor labelled `release: prometheus`. Bundled minio test stack disabled — local FS is fine for M1.
- `datasource.yaml`: Grafana datasource UID `tempo`, `tracesToLogsV2` deep-link keyed on tag `correlation_id` → Loki datasource UID `loki`, plus `serviceMap` + `nodeGraph` + `lokiSearch` wired to the matching datasource UIDs. Closes the cross-signal loop.
- `README.md`: Helm install runbook, OTLP smoke via `equinix-labs/otel-cli` from a debug pod, 5-row troubleshooting table (OOM-kill recipe for noisy span pipelines, service-graph empty cause, deep-link miss diagnostic).
- `yaml.safe_load_all` parses 2/2 files clean.

**T026 — OpenTelemetry SDK shared lib (`services/_shared/otel/`):**

Three production modules + two test files:

- `bootstrap.py`: `OTelSettings(BaseSettings)` with `env_prefix=OTEL_`, defaults pointing at the T025 Tempo Service. `configure_tracing(service_name)` is idempotent via a module-level `_configured` latch — the second call is a no-op and prevents 2x exporter wiring on dev reload. `current_correlation_id()` / `set_correlation_id()` round-trip a UUID4 via `ContextVar`, mirrored into `opentelemetry.baggage` when the SDK is present (best-effort; ContextVar is authoritative for logging filters either way). `OTEL_SDK_DISABLED=true` short-circuits the bootstrap so unit tests can run without the SDK installed.
- `instrument.py`: `instrument_fastapi(app)` adds a correlation-ID middleware that reads `x-correlation-id` header → falls back to baggage → generates UUID4, then mirrors back on the response. `instrument_kafka` wraps aiokafka. `instrument_httpx` wraps the agent-tool HTTP client. `traced_tool(name=None)` decorator for OpenAI Agents-SDK tool functions — sync + async, graceful passthrough when SDK is missing (so the same code path runs in unit tests). `CorrelationIdLogFilter` + `install_log_filter` so JSON log lines carry `correlation_id` for Promtail (T024) to lift into a Loki label.
- `__init__.py`: clean public surface re-exporting the 8 callables.
- `README.md`: public API table, wiring contract example for FastAPI + kafka-consumer + agent tool, env-var matrix, ASCII propagation diagram (HTTP header ↔ baggage ↔ Kafka header ↔ ContextVar ↔ Loki label ↔ Tempo span attribute), test-surface notes.

Wired into existing service entrypoints (additive only; failure-isolated):

- `services/api/main.py`: prepends repo-root to `sys.path` so `services._shared.otel` resolves from any cwd; wraps shared-lib import in `try/except ImportError`; on success calls `configure_tracing(service_name="api")` + `instrument_fastapi(app)` + `instrument_httpx()` + `install_log_filter()` after the existing `add_middleware`/`add_exception_handler` calls.
- `services/kafka-consumer/main.py`: same sys.path trick + try/except guard; on success calls `configure_tracing("kafka-consumer")` + `instrument_kafka()` + `instrument_httpx()` + `install_log_filter()` before the consumer starts.

Dependencies pinned in `services/api/requirements.txt`:

- opentelemetry-api == 1.27.0
- opentelemetry-sdk == 1.27.0
- opentelemetry-exporter-otlp-proto-grpc == 1.27.0
- opentelemetry-instrumentation-fastapi == 0.48b0
- opentelemetry-instrumentation-aiokafka == 0.48b0
- opentelemetry-instrumentation-httpx == 0.48b0

**Tests:**

- `test_otel_bootstrap.py` — 12 cases: correlation-id round-trip (set returns provided value / generates UUID when None / generates UUID when empty / initial is None), `OTelSettings` (defaults / `OTEL_*` env overrides), `configure_tracing` (disabled flag returns False / idempotent second call returns False / first call after reset trips the latch), constants (baggage key value / header is lowercase per Starlette convention).
- `test_otel_instrument.py` — 10 cases: `traced_tool` passthrough for sync+async (returns value, propagates exceptions, preserves `__name__`), `instrument_kafka` / `instrument_httpx` graceful return without their auto-instrumentation libs, `CorrelationIdLogFilter` injects `-` when no ID / injects active ID, `install_log_filter` is idempotent.
- All 22 new tests run **without OpenTelemetry SDK installed** by design — that is the bootstrap module's contract.
- Full shared suite `pytest services/_shared/tests/ -q` → **86 passed in 4.84s** (21 redactor + 26 resolver + 11 audit + 7 resolver-audit + 12 OTel bootstrap + 9 OTel instrument).

**Tasks.md state:**

- T024 / T025 / T026 each annotated with full implementation details. Checkboxes **remain `[ ]`** for all three — the acceptance clauses are operator-gated (live cluster + Helm install required for "log line searchable in Loki", "trace appears in Tempo UI", and "synthetic curl produces complete trace visible in Tempo"). Same gating pattern as T018–T022 from PHRs 018–020/024.
- **[X] unchanged**: still 15 (T001, T004–T017).
- **Still [ ]**: T002, T003, T018, T019, T020, T021, T022, T023, T024, T025, T026 (all operator-gated), T027–T100.

**Cross-signal correlation contract closed:**

```
HTTP request --x-correlation-id--> FastAPI middleware
                                        ↓
                                 ContextVar + OTel baggage
                                        ↓
                         (logging filter)        (traced_tool span attr)
                                ↓                          ↓
                         Loki label "correlation_id"   Tempo span tag "correlation_id"
                                ↓                          ↓
                         Grafana derivedFields → Tempo deep-link
                         Grafana tracesToLogsV2 → Loki deep-link
```

Same key (`correlation_id`) on all three signals — Prometheus exemplars + Loki labels + Tempo span attributes — closes the FR-027 / SC-019 loop end-to-end (operator-gated until cluster brought up).

## Outcome

- ✅ Impact: Sub-Phase 2 observability stack is fully scaffolded — three signals (metrics from T022, logs from T024, traces from T025) share a single `correlation_id` join key delivered by the T026 shared lib. Wired into the two service entrypoints that exist as real code today (api, kafka-consumer); gmail/whatsapp services remain skeleton-only and will pick up the same import pattern when their real code lands.
- 🧪 Tests: `pytest services/_shared/tests/` → 86 passed in 4.84s. 22 new T026 cases all green. YAML validation: 5/5 docs (Loki + Tempo) parse via `yaml.safe_load_all`. AST parse: 7/7 modified Python files clean.
- 📁 Files: 17 written/modified — 4 Loki manifests + README, 2 Tempo manifests + README, 4 shared OTel modules + README, 2 test files, 2 service entrypoints, 1 requirements.txt, 1 tasks.md.
- 🔁 Next prompts: real tasks.md **T027 / T028 / T029** — GitHub Actions CI (build + tests + Trivy) / container-build (build + sign + push to GHCR) / staging deploy (auto-rollout on merge to main). After that **T030** — end-to-end obs smoke test that exercises the full correlation_id loop end-to-end (will close the operator-gated acceptance for T022/T023/T024/T025/T026 in one shot).
- 🧠 Reflection: The "import-safe by construction" pattern (every optional OTel import wrapped in try/except inside the function that uses it) lets the same shared lib run in production with the SDK installed AND in unit tests without it. This avoided the "we need a separate test fake" trap and kept the test count high (22 new cases, zero new fixtures).

## Evaluation notes (flywheel)

- Failure modes observed: First draft tried `from opentelemetry import baggage` at module top of bootstrap.py — would crash kafka-consumer test runs without the SDK. Refactored to per-function lazy import inside `set_correlation_id` and the two `configure_tracing` branches.
- Graders run and results (PASS/FAIL): YAML validation across 5 manifests — PASS. AST parse across 7 Python files — PASS. pytest shared suite — PASS (86/86). Operator-gated live checks — DEFERRED (no cluster).
- Prompt variant (if applicable): n/a (single-shot batch).
- Next experiment (smallest change to try): once a cluster is reachable, run the T030 end-to-end smoke test (curl → trace + log + metric correlated by single UUID within 30s) and flip every operator-gated row in one batch.
