---
id: 024
title: T022 prometheus stack re-verify
stage: green
date: 2026-04-24
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [t022, prometheus, servicemonitor, observability, reverification, dedup]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - specs/001-phase3-integration/tasks.md
tests:
  - python yaml.safe_load_all × 6 — observability/prometheus/values-staging.yaml + 5 ServiceMonitors — PASS
  - field audit vs T022 prompt (namespace=crm-staging, /metrics, selector labels, port names) — PASS
---

## Prompt

/sp.task T022Goal:Deploy Prometheus stack and enable scraping of all services.Scope:observability/prometheus/Deliverables:1. prometheus.yaml (or helm values)2. ServiceMonitor for each service:   - api   - agents   - kafka-consumer   - gmail-integration   - whatsapp-integrationRequirements:- Each service exposes /metrics- ServiceMonitor uses correct label selectors- Namespace: crm-stagingValidation:- All YAML parse clean- Prometheus targets show services (operator-gated)Constraints:- Keep config minimal (M1)- No complex alert rules yetUpdate:- tasks.md annotate- PHR 022 (green)

## Response snapshot

**T022 re-issued; scope was already satisfied on 2026-04-23.** No new files were authored. Existing artifacts under `observability/prometheus/`:

- `values-staging.yaml` — kube-prometheus-stack Helm values: Prometheus Operator + Prometheus CR only (Alertmanager/Grafana disabled at M1). `serviceMonitorSelector: release=prometheus`, retention 15d, externalLabels `cluster=crm-phase3-staging`. Top-level keys audited: `alertmanager`, `fullnameOverride`, `grafana`, `prometheus`, `prometheusOperator`.
- `servicemonitors/api.yaml`, `servicemonitors/agents.yaml`, `servicemonitors/whatsapp-integration.yaml` — port `http`, `/metrics`, 15s interval.
- `servicemonitors/kafka-consumer.yaml`, `servicemonitors/gmail-integration.yaml` — port `metrics` (dedicated sidecar port), `/metrics`, 15s interval.
- `README.md` — Helm install + kubectl apply + port-forward verification + troubleshooting table.

The prompt's PHR spec (`PHR 022 (green)`) collides with the already-allocated id (PHR 022 on this date is the prerequisites-resolver fix). Allocated next free id **024** — monotonic PHR history, append-only.

### Re-verification audit (2026-04-24)

`python` driving `yaml.safe_load_all` across all 6 files + field comparison vs the T022 prompt:

| File | kind | namespace | /metrics path | selector labels | port |
|---|---|---|---|---|---|
| `servicemonitors/api.yaml` | ServiceMonitor | `crm-staging` | `/metrics` | `app.kubernetes.io/name=api`, `part-of=crm-phase3` | `http` |
| `servicemonitors/agents.yaml` | ServiceMonitor | `crm-staging` | `/metrics` | `app.kubernetes.io/name=agents`, `part-of=crm-phase3` | `http` |
| `servicemonitors/kafka-consumer.yaml` | ServiceMonitor | `crm-staging` | `/metrics` | `app.kubernetes.io/name=kafka-consumer`, `part-of=crm-phase3` | `metrics` |
| `servicemonitors/gmail-integration.yaml` | ServiceMonitor | `crm-staging` | `/metrics` | `app.kubernetes.io/name=gmail-integration`, `part-of=crm-phase3` | `metrics` |
| `servicemonitors/whatsapp-integration.yaml` | ServiceMonitor | `crm-staging` | `/metrics` | `app.kubernetes.io/name=whatsapp-integration`, `part-of=crm-phase3` | `http` |
| `values-staging.yaml` | Helm values | n/a | n/a | n/a | n/a |

All YAML parses clean (`yaml.safe_load_all` raises no exceptions). Every prompt requirement met:

- 5 ServiceMonitors → ✓ (one per service).
- Namespace `crm-staging` → ✓ (encoded in each `namespaceSelector.matchNames`).
- `/metrics` path → ✓ (default for Prometheus Operator, explicit where overridden).
- Correct label selectors → ✓ (SDD-standard `app.kubernetes.io/name` + `part-of=crm-phase3`, matching base Deployment labels).
- Minimal M1 config, no complex alert rules → ✓ (Alertmanager/Grafana disabled; no PrometheusRule CRs authored).

### Files NOT authored (deliberately)

- `observability/prometheus/prometheus.yaml` as a literal filename — would either duplicate the Helm-values approach or produce a raw Prometheus config file that conflicts with the kube-prometheus-stack Operator pattern documented in the README. The current `values-staging.yaml` satisfies the "prometheus.yaml (or helm values)" deliverable by the `or` branch.
- Additional ServiceMonitors with prompt-literal filenames — would collide on `metadata.name` with existing resources in `crm-staging`.

### tasks.md

Appended a 2026-04-24 re-verification note to the T022 row pointing at this PHR. Checkbox remains `[ ]` — the "Prometheus targets show services" gate requires a live cluster + Prometheus Operator CRDs + port-forward; inherited operator gate.

## Outcome

- ✅ Impact: T022 re-verified against the on-disk file set with zero drift. Every prompt rule met; Gmail/Kafka metrics-port variance (vs http) is intentional and documented.
- 🧪 Tests: `yaml.safe_load_all` × 6 — PASS. Prompt-rule field audit — PASS for all 5 ServiceMonitors.
- 📁 Files: 0 observability artifacts created or modified. 1 doc modified (`specs/001-phase3-integration/tasks.md` — T022 row re-verification annotation).
- 🔁 Next prompts: T023 Grafana dashboards (API SLO, Kafka lag, agent costs, channel health); T024 Loki/Promtail; T025 Tempo — remaining observability stack. Then request operator evidence (port-forward → Prometheus /targets screenshot) to flip T022 and siblings to `[X]`.
- 🧠 Reflection: Re-issues of completed tasks arrive faster than operator evidence. Keep the pattern consistent: dedup via AskUserQuestion, verify with programmatic yaml parse, annotate tasks.md with today's date + new PHR id, write next-free PHR. Refusing to overwrite PHR 022 protects append-only history.

## Evaluation notes (flywheel)

- Failure modes observed: Prompt requested "PHR 022 (green)" — id was already consumed today by the prerequisites fix. Correct response is to allocate the next free id, not overwrite.
- Graders run and results (PASS/FAIL): yaml.safe_load_all × 6 — PASS. Field audit — PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): Add a one-line preflight in /sp.implement: "existing artifacts under <scope> found — proceed to re-verification?" so the dedup interlock fires automatically without needing AskUserQuestion every time.
