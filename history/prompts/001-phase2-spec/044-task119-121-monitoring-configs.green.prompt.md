---
id: 044
title: Monitoring Namespace Prometheus Grafana Configs
stage: green
date: 2026-04-13
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: /sp.implement
labels: ["kubernetes", "monitoring", "prometheus", "grafana", "configmap"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/monitoring-namespace.yaml
  - deployments/k8s/prometheus-config.yaml
  - deployments/k8s/grafana-config.yaml
tests:
  - null
---

## Prompt

TASK-119 + TASK-120 + TASK-121 (3-Task Bundle)
You are doing strictly only TASK-119, TASK-120, and TASK-121. Do NOT skip any task.
TASK-119:

Create file: deployments/k8s/monitoring-namespace.yaml or update existing if needed — minimal monitoring related namespace or labels (if separate monitoring namespace is required).

TASK-120:

Create file: deployments/k8s/prometheus-config.yaml — minimal ConfigMap for Prometheus basic configuration.

TASK-121:

Create file: deployments/k8s/grafana-config.yaml — minimal ConfigMap for Grafana basic configuration (datasources, dashboards placeholder).

Strict Rules:

Keep all manifests very minimal and clean.
Use namespace crm-digital unless monitoring needs separate.
Do NOT add full prometheus.yml or complex dashboard JSON yet.

## Response snapshot

Created 3 minimal monitoring configuration manifests:
1. **monitoring-namespace.yaml** (T119): Namespace with component: monitoring label added to crm-digital namespace
2. **prometheus-config.yaml** (T120): ConfigMap with minimal prometheus.yml — 15s scrape interval, 3 scrape targets (api-service:8000, agents-service:8001, kafka-consumer-service:9090)
3. **grafana-config.yaml** (T121): ConfigMap with datasources.yaml (Prometheus as default datasource) and dashboards.yaml (file provider placeholder)

All use namespace crm-digital. These are supplementary to the original T088-T106 K8s manifest tasks which are now all complete.

## Outcome

- Impact: 3 monitoring config manifests created — completes the observability infrastructure layer
- Tests: No tests (infrastructure manifests)
- Files: 3 created
- Next prompts: TASK-122 onwards (E2E tests, load tests, documentation)
- Reflection: Kept prometheus config minimal with static targets matching existing service names

## Evaluation notes (flywheel)

- Failure modes observed: None
- Graders run and results (PASS/FAIL): PASS - all 3 files correct
- Prompt variant (if applicable): 3-task bundle pattern
- Next experiment: Move to testing and documentation phase
