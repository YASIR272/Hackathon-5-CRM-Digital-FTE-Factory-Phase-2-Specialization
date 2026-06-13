---
id: 032
title: T040 T041 T042 Webform DLQ Grafana
stage: green
date: 2026-04-27
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [phase3, web-form, dlq-handler, grafana, kubernetes, ingress, hpa, T040, T041, T042]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/base/web-form/deployment.yaml
  - deployments/k8s/base/web-form/service.yaml
  - deployments/k8s/base/web-form/configmap.yaml
  - deployments/k8s/base/web-form/kustomization.yaml
  - deployments/k8s/hpa/hpa-web-form.yaml
  - deployments/k8s/ingress/web-form-ingress.yaml
  - deployments/k8s/base/dlq-handler/deployment.yaml
  - deployments/k8s/base/dlq-handler/service.yaml
  - deployments/k8s/base/dlq-handler/configmap.yaml
  - deployments/k8s/base/dlq-handler/serviceaccount.yaml
  - deployments/k8s/base/dlq-handler/kustomization.yaml
  - deployments/k8s/base/kustomization.yaml
  - observability/grafana/dashboards/channel-health.json
  - specs/001-phase3-integration/tasks.md
tests:
  - services/_shared/tests/ → 86 passed in 0.98s (regression-free)
  - services/kafka-consumer/tests/ → 14 passed in 0.15s (regression-free)
  - services/dlq-handler/tests/ → 9 passed in 0.06s (regression-free)
  - yaml.safe_load_all × 12 PASS on every authored manifest
  - json.load PASS on the updated channel-health.json (7 panels, ids unique, version=2)
---

## Prompt

pattern used in previous observability and deployment tasks (T016–T023, T040 acceptance style).Use **PHR 032** for this batch.Stay strictly within T040–T042.Begin implementation now.

## Response snapshot

Strictly scoped to T040, T041, T042 within Sub-phase 3 (Web Form Go-Live). Followed
the T016–T023 deployment + observability pattern: each tier gets its own
`deployments/k8s/base/<name>/` directory with its own kustomization, HPAs live in
`deployments/k8s/hpa/`, Ingress lives in `deployments/k8s/ingress/`, and the
parent base kustomization aggregates everything.

T040 — web-form K8s manifests:

- Deployment with `replicas: 2` (single-pod-kill safety floor), Pod-level
  securityContext (`runAsNonRoot`, uid 1001 = the `nextjs:1001` user baked into
  T033's Dockerfile), container-level lockdown (`readOnlyRootFilesystem`,
  `capabilities.drop: [ALL]`), two `emptyDir` volumes (`/app/.next/cache`, `/tmp`),
  Downward-API-driven `BACKEND_API_URL` so the same manifest works in any
  namespace overlay.
- Service: ClusterIP, named ports throughout.
- ConfigMap with `NEXT_PUBLIC_RECAPTCHA_SITE_KEY` deliberately absent so the
  operator opts in per environment.
- HPA: 2→5 replicas, CPU target 70% (matches the Deployment floor exactly).
- Ingress: three path rules (`/support`, `/api/submit`, `/_next`), nginx rate
  limit annotations, cert-manager staging issuer, `${STAGING_DOMAIN}` envsubst
  pattern matching the existing api-ingress.

T041 — DLQ handler K8s manifests:

- Deployment with `replicas: 1` + `strategy: Recreate` (single-consumer-group
  invariant + clean rebalance on rollout). Dedicated SA with IRSA placeholder.
  uid 10001 distinct from web-form's 1001 to prevent uid leakage. TCP probes on
  the metrics port (M1 placeholder lifecycle has no HTTP /healthz yet). Resource
  budget intentionally smaller than kafka-consumer since DLQ load is residual.
- Service: headless ClusterIP exposing only the metrics port.
- ConfigMap mirrors `services/dlq-handler/config.py` defaults; surfaces the
  T039 retry-budget knob (`DLQ_MAX_ATTEMPTS=3`) and depth-alert window
  (`DLQ_DEPTH_ALERT_WINDOW_SECONDS=300` matching the spec exactly).
- ServiceAccount in its own file so kustomize renders it before the Deployment
  references it.

T042 — Grafana channel-health panels:

- Three new panels appended to the existing T023 dashboard (rather than spun
  off into a new file) so the operator's "one dashboard per channel concept"
  mental model holds:
  - Panel 5: web form submissions/s by status (timeseries).
  - Panel 6: web form error ratio (5m, stat) — same `clamp_min(..., 1)`
    denominator-guard pattern as the T023 webhook-error-ratio panels, same
    threshold colours for cross-channel consistency.
  - Panel 7: web form submission p95 latency (timeseries, full-width) —
    threshold steps anchored on spec SC-013 (`p95 < 3s` → red ≥ 3s, orange ≥ 1.5s).
- Dashboard `version` bumped 1 → 2 so re-import via the T024 provisioning loop
  swaps in cleanly. Tag `webform` added.

Validation:

- `yaml.safe_load_all` × 12 PASS on every authored manifest; kinds dump exactly
  matches expectations (Deployment, Service, ConfigMap, Kustomization,
  HorizontalPodAutoscaler, Ingress, ServiceAccount).
- `json.load` PASS on `channel-health.json`; `panel_count = 7`; ids unique
  `[1,2,3,4,5,6,7]`; `uid = phase3-channel-health` preserved; `version = 2`;
  tags include `webform`.
- Regression sweep: 86 shared + 14 kafka-consumer + 9 dlq-handler = **109 passed**,
  zero regressions.

Live cluster gates (`kubectl apply -k` + `curl -I https://<staging>/support`,
pod-running-and-consuming, 10-synthetic-form smoke against the dashboard) remain
operator-gated as documented in each annotation.

## Outcome

- ✅ Impact: Web form + DLQ handler tiers are wireable into any cluster overlay; channel-health dashboard now covers all three Phase 3 channels.
- 🧪 Tests: 109 unit tests still passing; 12 YAML files + 1 JSON dashboard parse clean.
- 📁 Files: 13 new (web-form ×4, dlq-handler ×5, hpa-web-form, web-form-ingress, base kustomization edit, channel-health.json edit) + 1 modified (tasks.md).
- 🔁 Next prompts: T043 (Playwright E2E `tests/e2e/webform/submission.spec.ts` with staged pod-kill mid-run) → T044 (web form runbook entry) to close out Sub-phase 3, then onto Sub-phase 4 (Gmail).
- 🧠 Reflection: Mirroring the existing api-ingress / api-deployment patterns kept the new manifests trivially reviewable; the only design choice that needed thought was the DLQ handler's `replicas: 1 + strategy: Recreate` decision, which falls out cleanly from "one consumer group per `*.dlq` topic, dedup at the broker level". Distinct uid namespaces (1001 vs 10001) is a small thing but worth doing while we're stamping new tiers from scratch — once a uid is in production it's painful to change.

## Evaluation notes (flywheel)

- Failure modes observed: none — all manifests parsed clean on first authoring; dashboard JSON validated on first edit.
- Graders run and results (PASS/FAIL): yaml.safe_load_all × 12 PASS; json.load × 1 PASS; pytest × 3 PASS (86/14/9).
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): when the DLQ handler grows an HTTP /healthz surface (likely with the M2 polish migration that lands `dlq_parked_messages` as a real schema migration), swap the TCP probes for HTTP probes so the readiness signal includes "Kafka consumer group is actually subscribed", not just "process is alive".
