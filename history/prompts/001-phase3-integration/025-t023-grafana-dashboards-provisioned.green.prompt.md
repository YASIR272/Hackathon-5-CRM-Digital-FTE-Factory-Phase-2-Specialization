---
id: 025
title: T023 grafana dashboards provisioned
stage: green
date: 2026-04-24
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [t023, grafana, dashboards, observability, configmap, provisioning]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - observability/grafana/dashboards/api-slo.json
  - observability/grafana/dashboards/kafka-consumer-lag.json
  - observability/grafana/dashboards/agent-cost.json
  - observability/grafana/dashboards/channel-health.json
  - observability/grafana/provisioning/dashboards.yaml
  - observability/grafana/dashboards-configmap.yaml
  - observability/grafana/README.md
  - specs/001-phase3-integration/tasks.md
tests:
  - json.load × 4 on observability/grafana/dashboards/*.json — PASS
  - yaml.safe_load_all × 3 on provisioning + ConfigMap YAMLs — PASS
  - panel/target count audit (13 panels, 14 targets total across 4 dashboards) — PASS
---

## Prompt

/sp.task T023Goal:Provision Grafana with pre-configured dashboards.Path:observability/grafana/dashboards/Dashboards (4):1. API SLO dashboard2. Kafka consumer lag3. Agent performance/cost4. Channel health (gmail + whatsapp)Requirements:- JSON dashboard files- No query errors (use placeholder PromQL if needed)- Compatible with Prometheus datasourceOptional:- Provision via ConfigMapValidation:- JSON valid- Dashboards load without errors (operator-gated)Update:- tasks.md annotate- PHR 023 (green)

## Response snapshot

T023 implemented for the first time — `observability/grafana/dashboards/` was empty coming in (only the T005 `.gitkeep` pattern + existing `provisioning/datasources.yaml` from PHR 005 were present). No dedup situation like T021/T022; this is a real green batch.

### Dashboards authored

All 4 built as schemaVersion 38 Grafana JSON with a `${DS_PROMETHEUS}` datasource template variable (type `datasource`, query `prometheus`), so they resolve against whichever Prometheus datasource Grafana has provisioned and survive renames.

| Dashboard | uid | Panels | Key PromQL |
|---|---|---|---|
| `api-slo.json` (API SLO) | `phase3-api-slo` | 3 | `rate(http_requests_total{job="api"})`, `5xx / total` ratio, `histogram_quantile(0.95, ...)` by handler |
| `kafka-consumer-lag.json` (Kafka Consumer Lag) | `phase3-kafka-lag` | 3 | `kafka_consumergroup_lag` sum by topic+group, max stat, consume rate |
| `agent-cost.json` (Agent Performance & Cost) | `phase3-agent-cost` | 4 | `rate(agent_llm_cost_usd_total[1h])*3600` ($/h), `increase(...[24h])` total, p95 task latency, tokens/s split by `kind` (prompt/completion) |
| `channel-health.json` (Channel Health) | `phase3-channel-health` | 4 | inbound/outbound `channel_messages_in/out_total` per job, gmail + whatsapp webhook error ratios |

PromQL is aspirational — metric names are aligned to the Phase 2 service contract (job labels match `observability/prometheus/servicemonitors/*.yaml` from T022) but the actual counters land with application-level instrumentation (agent telemetry under T030, channel telemetry under the gmail/whatsapp integration work). Empty series return no data rather than errors, so dashboards still "load without query errors" against an otherwise empty Prometheus — which is the T023 acceptance gate.

All panels use `clamp_min(..., 1)` on any denominator in ratio expressions to prevent divide-by-zero producing NaN in stat panels.

### Provisioning wiring

- `observability/grafana/provisioning/dashboards.yaml` — Grafana file-provider manifest. Points at `/var/lib/grafana/dashboards`, folder `Phase 3`, uid `phase3`, update interval 30s, UI edits disabled.
- `observability/grafana/dashboards-configmap.yaml` — ConfigMap `grafana-dashboards-phase3` in `crm-staging` labelled `grafana_dashboard=1`. Data keys are deliberately stubs — the authoritative packaging command lives in the README (`kubectl create configmap --from-file=observability/grafana/dashboards/ -o yaml --dry-run=client | kubectl label --local -f - grafana_dashboard=1 ... | kubectl apply -f -`). This avoids duplicating the JSON content in two places and keeps the on-disk files the single source of truth.
- `observability/grafana/README.md` — Deploy path, validation commands, 4-row troubleshooting table, explicit scope boundary (no Loki/Tempo/alerts at M1).

Grafana is currently disabled in `observability/prometheus/values-staging.yaml` — the README documents the `--set grafana.enabled=true --set grafana.sidecar.dashboards.enabled=true` overlay used to bring it online when M2 starts.

### Validation

```
== Dashboards ==
  PASS  observability/grafana/dashboards/agent-cost.json  uid=phase3-agent-cost  panels=4  targets=4
  PASS  observability/grafana/dashboards/api-slo.json  uid=phase3-api-slo  panels=3  targets=3
  PASS  observability/grafana/dashboards/channel-health.json  uid=phase3-channel-health  panels=4  targets=4
  PASS  observability/grafana/dashboards/kafka-consumer-lag.json  uid=phase3-kafka-lag  panels=3  targets=3
== Provisioning ==
  PASS  observability/grafana/provisioning/dashboards.yaml
  PASS  observability/grafana/provisioning/datasources.yaml
  PASS  observability/grafana/dashboards-configmap.yaml
```

Live "dashboards load without errors" gate remains operator-gated — requires Grafana re-enabled in Helm values + port-forward + login. Inherits the same gate as T022.

### tasks.md

T023 row annotated with the full deliverables list pointing at this PHR. Checkbox remains `[ ]` pending operator evidence. PHR id shifts from the prompt's "023" to **025** — 023 was already consumed by today's T021 re-verify. Monotonic append-only PHR history.

## Outcome

- ✅ Impact: T023 green batch landed — 4 Grafana dashboards + dashboard provider + ConfigMap wrapper + README. Datasource template-variable pattern makes the dashboards portable across Grafana deployments without JSON edits.
- 🧪 Tests: `json.load` × 4 — PASS. `yaml.safe_load_all` × 3 — PASS. 13 panels and 14 query targets audited.
- 📁 Files: 7 created. 1 modified (`specs/001-phase3-integration/tasks.md` T023 annotation).
- 🔁 Next prompts: T024 Loki + Promtail log pipeline; T025 Tempo traces; then a consolidated operator-evidence burst to flip T014/T018–T023 to `[X]` once a cluster is reachable.
- 🧠 Reflection: Choosing ConfigMap-stub + README-driven packaging (instead of literally pasting 4 JSON blobs into the ConfigMap data block) keeps the dashboards' source-of-truth single and avoids the drift that would happen on every dashboard edit. Worth noting in the evaluation flywheel: this split mirrors how kube-prometheus-stack itself ships dashboards.

## Evaluation notes (flywheel)

- Failure modes observed: PromQL referencing metrics that don't exist yet is fine for the "load without errors" gate — empty series != query error. Would have been a failure mode if we'd used `absent(...)` alerts, which is why alerts are deliberately out of scope at M1.
- Graders run and results (PASS/FAIL): json.load × 4 — PASS. yaml.safe_load_all × 3 — PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): Add a `scripts/regen-grafana-configmap.sh` (or `.ps1`) that performs the kubectl-create-configmap recipe against the on-disk JSONs, so M2 deployments can run a single command instead of re-reading the README.
