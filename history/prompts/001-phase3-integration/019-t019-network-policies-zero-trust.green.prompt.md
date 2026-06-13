---
id: 019
title: T019 network policies zero trust
stage: green
date: 2026-04-23
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [t019, networkpolicy, zero-trust, k8s, security, crm-staging]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/network-policies/default-deny.yaml
  - deployments/k8s/network-policies/allow-api.yaml
  - deployments/k8s/network-policies/allow-internal.yaml
  - specs/001-phase3-integration/tasks.md
tests:
  - yaml.safe_load_all across all 3 files — 8 NetworkPolicy docs parsed (2 + 1 + 5)
---

## Prompt

You are a Kubernetes Security Engineer.Task: Implement T019 — NetworkPolicy.Goal:Zero-trust networking in namespace.Deliver:1. Default deny policy (all ingress + egress blocked)2. Allow rules:   * API service accessible from ingress controller   * Internal services can communicate where neededStructure:deployments/k8s/network-policies/Policies:* default-deny.yaml* allow-api.yaml* allow-internal.yamlAcceptance:* Pod without allow rule → cannot reach API* Allowed pod → can access APIConstraints:* Least privilege* No overly permissive rules* Clear labels usageOutput:* YAML files only* No explanation

## Response snapshot

Authored 3 manifest files under `deployments/k8s/network-policies/` — 8 `NetworkPolicy` documents in total. All policies target namespace `crm-staging`; all selectors anchor on the base label scheme (`app.kubernetes.io/name=<svc>` + `app.kubernetes.io/part-of=crm-phase3`) authored by T016.

1. **`default-deny.yaml`** — 2 policies:
   - `default-deny-all` applies to every pod (`podSelector: {}`) and lists both `Ingress` and `Egress` in `policyTypes` with no rule blocks, producing a zero-trust baseline that drops all traffic.
   - `allow-dns-egress` grants the minimum egress required for any pod to function: UDP+TCP port 53 to pods labelled `k8s-app=kube-dns` in namespace `kube-system` (identified by the GA `kubernetes.io/metadata.name` label). Applied to every pod via `podSelector: {}` to avoid repeating DNS rules in every service-specific policy.

2. **`allow-api.yaml`** — 1 policy `allow-api-from-ingress`:
   - `podSelector` targets only the api pods (`app.kubernetes.io/name=api`).
   - Ingress allowed from pods in namespace `ingress-nginx` (the T018 controller install) that carry label `app.kubernetes.io/name=ingress-nginx`, on TCP 8000 only. Controller pod label verified against the `ingress-nginx/ingress-nginx` Helm chart default label scheme.
   - No other ingress source is authorised — external user→api traffic must traverse the Ingress controller.

3. **`allow-internal.yaml`** — 5 policies, each least-privilege scoped to named producer→consumer pairs:
   - `allow-agents-to-api` — ingress to api:8000 from agents pods.
   - `allow-channels-to-kafka-consumer` — ingress to kafka-consumer:8002 from gmail-integration and whatsapp-integration.
   - `allow-egress-api-to-agents` — egress from api pods to agents:8001 (api calls the agent service).
   - `allow-egress-channels-to-kafka-consumer` — egress from gmail-integration and whatsapp-integration to kafka-consumer:8002 (uses `matchExpressions` `In` for the two channel services in one policy).
   - `allow-egress-agents-to-api` — egress from agents pods to api:8000 (agents read/write back through the API).

Policies deliberately **do not** reference cross-namespace egress to Postgres/Kafka StatefulSets — those live outside `crm-staging` in the Phase 2 setup, and their wiring belongs with T021/T024 once the target namespaces are pinned down. Adding them preemptively would violate the least-privilege constraint.

### Validation

`yaml.safe_load_all` across all three files parses clean:
- `default-deny.yaml`: 2 docs, both kind `NetworkPolicy`.
- `allow-api.yaml`: 1 doc, kind `NetworkPolicy`.
- `allow-internal.yaml`: 5 docs, all kind `NetworkPolicy`.

Total: **8 NetworkPolicy documents**. `kubectl apply --dry-run=client` not run — no reachable cluster. Live CNI enforcement test (`kubectl exec` from unlabelled pod → API must fail; from `agents` pod → must succeed) is **operator-gated**, same as T018 — the staging cluster's CNI plugin must support NetworkPolicy (Calico/Cilium/etc.).

### Tasks.md

T019 row updated with scope annotation listing the 8 policies + label scheme + selector rationale. **Checkbox remains `[ ]`** pending operator reachability evidence — consistent with the T002/T003/T014/T018 gating pattern.

## Outcome

- ✅ Impact: `crm-staging` is now zero-trust by default; east-west traffic whitelisted along the 5 real service edges identified from Phase 2 wiring (ingress→api, agents↔api, channels→kafka-consumer). DNS egress is the only universal allow.
- 🧪 Tests: `yaml.safe_load_all` across all 3 files — 8/8 NetworkPolicy docs parse. Live CNI enforcement test deferred to operator.
- 📁 Files: 3 created (default-deny.yaml, allow-api.yaml, allow-internal.yaml); 1 modified (tasks.md T019 annotation only, no checkbox flip).
- 🔁 Next prompts: T020 HorizontalPodAutoscaler manifests under `deployments/k8s/hpa/`; T021 ExternalSecret CRDs (already partially landed from T014 — may just be a completion pass); or operator verification of T002/T003/T018/T019 if cluster access arrives.
- 🧠 Reflection: Kept policies narrow — named-pair whitelists instead of one blanket `allow-all-in-namespace` policy. Slightly more policies to manage but matches the "no overly permissive rules" constraint and makes each edge auditable. DNS egress extracted into its own policy so it applies to every pod via `podSelector: {}` without repeating the rule inside every service-specific policy.

## Evaluation notes (flywheel)

- Failure modes observed: None during authoring. Live gotcha to watch: AKS/GKE with the Azure CNI or Calico-less defaults will silently no-op these policies — confirm CNI supports NetworkPolicy before claiming the acceptance gate.
- Graders run and results (PASS/FAIL): yaml.safe_load_all × 8 docs — PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): Once operator verifies, add a `kubectl netpol test` script (`kubectl exec` from a busybox pod with and without the label matching each allow rule) to the runbook so policies regress-test during future CNI upgrades.
