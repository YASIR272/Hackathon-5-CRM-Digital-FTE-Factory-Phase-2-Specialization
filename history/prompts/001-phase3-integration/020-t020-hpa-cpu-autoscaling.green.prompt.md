---
id: 020
title: T020 hpa cpu autoscaling
stage: green
date: 2026-04-23
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [t020, hpa, autoscaling, k8s, cpu, crm-staging]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/hpa/hpa-api.yaml
  - deployments/k8s/hpa/hpa-agents.yaml
  - deployments/k8s/hpa/hpa-kafka-consumer.yaml
  - deployments/k8s/hpa/hpa-gmail-integration.yaml
  - deployments/k8s/hpa/hpa-whatsapp-integration.yaml
  - specs/001-phase3-integration/tasks.md
tests:
  - yaml.safe_load across all 5 HPAs — kinds, min/max/CPU target verified
---

## Prompt

You are a Kubernetes Autoscaling Engineer.Task: Implement T020 — Horizontal Pod Autoscalers.Goal:Auto-scale all services based on CPU.Services:* api* agents* kafka-consumer* gmail-integration* whatsapp-integrationRequirements:* CPU target: 70%* minReplicas: 1* maxReplicas: 5 (api can be 10)Files:deployments/k8s/hpa/Each service:* hpa-<service>.yamlAcceptance:* kubectl apply works* HPA objects visible* CPU load triggers scaling (simulated)Constraints:* Use autoscaling/v2* Keep simple (no complex metrics yet)Output:* YAML only* No explanation

## Response snapshot

Authored 5 `autoscaling/v2 HorizontalPodAutoscaler` manifests under `deployments/k8s/hpa/`, one per service, all in namespace `crm-staging`. Shape is identical apart from `maxReplicas`:

| File | Target Deployment | min | max | CPU target |
|---|---|---|---|---|
| `hpa-api.yaml` | `api` | 1 | **10** | 70% Utilization |
| `hpa-agents.yaml` | `agents` | 1 | 5 | 70% Utilization |
| `hpa-kafka-consumer.yaml` | `kafka-consumer` | 1 | 5 | 70% Utilization |
| `hpa-gmail-integration.yaml` | `gmail-integration` | 1 | 5 | 70% Utilization |
| `hpa-whatsapp-integration.yaml` | `whatsapp-integration` | 1 | 5 | 70% Utilization |

Each HPA uses the modern `autoscaling/v2` API with a single `Resource` metric (`cpu`, `type: Utilization`). `scaleTargetRef` points at the matching `apps/v1 Deployment` by name (the Deployments were authored by T016 with identical names under `deployments/k8s/base/<svc>/deployment.yaml`). No custom metrics, no scaling behaviour overrides — kept minimal per the "keep simple (no complex metrics yet)" constraint.

Labels on each HPA match the base scheme (`app.kubernetes.io/name=<svc>`, `app.kubernetes.io/part-of=crm-phase3`) so they're selectable by the same tooling already in use.

### Validation

`yaml.safe_load` across all 5 files parses clean; fields confirmed programmatically:
- `hpa-api.yaml` → min=1, max=10, cpu=70%
- `hpa-agents.yaml` → min=1, max=5, cpu=70%
- `hpa-kafka-consumer.yaml` → min=1, max=5, cpu=70%
- `hpa-gmail-integration.yaml` → min=1, max=5, cpu=70%
- `hpa-whatsapp-integration.yaml` → min=1, max=5, cpu=70%

`kubectl apply --dry-run=client` NOT run — no reachable cluster. Live scale test (synthetic CPU load → scale-up within 2 min) is **operator-gated**; also requires `metrics-server` to be installed in the staging cluster (HPA Utilization metrics resolve via metrics.k8s.io).

### Tasks.md

T020 row updated with scope annotation listing the 5 HPAs + min/max per service + the metrics-server prerequisite. Prometheus-adapter custom metrics from the original Acceptance clause are deferred to T023/T024 when the monitoring stack is deployed. **Checkbox remains `[ ]`** pending operator scale-up evidence.

## Outcome

- ✅ Impact: Basic CPU-driven horizontal autoscaling defined for all 5 Phase 2 services. `api` given the higher `maxReplicas=10` per the user's spec (public-facing, primary SLO surface).
- 🧪 Tests: `yaml.safe_load` × 5 HPAs — all parse, fields match spec.
- 📁 Files: 5 created (`hpa-*.yaml` × 5); 1 modified (tasks.md T020 annotation only).
- 🔁 Next prompts: T021 ExternalSecret completion (mostly landed from T014), T022 Prometheus + ServiceMonitor deploy, T023 Grafana dashboard provisioning. Alternatively burst operator-verification of T002/T003/T018/T019/T020 if cluster access arrives.
- 🧠 Reflection: Deliberately did NOT add `behavior:` blocks (stabilizationWindowSeconds / policies). Default HPA behaviour is conservative (5-min scale-down window, 15-sec scale-up), which matches the user's "keep simple" + "scale-down behavior is conservative" clauses for free. Adding an explicit behaviour block now would force us to revisit it once we have real load data from the 24h chaos test (M6).

## Evaluation notes (flywheel)

- Failure modes observed: None. Known landmines for the live path: (1) metrics-server not installed → HPA shows `unknown` targets indefinitely; (2) Deployment container lacks CPU `requests` → Utilization math has no denominator and HPA refuses to scale. Base Deployments already set `resources.requests.cpu=100m` so (2) is covered.
- Graders run and results (PASS/FAIL): yaml.safe_load × 5 — PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): Once operator verifies, capture the actual scale-up latency against a `kubectl run --image=polinux/stress --limits=cpu=500m -- stress -c 2` synthetic load; use the number to set an SLO in the Phase 3 chaos gate script.
