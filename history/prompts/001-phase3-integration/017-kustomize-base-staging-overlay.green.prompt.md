---
id: 017
title: Kustomize base and staging overlay
stage: green
date: 2026-04-22
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [kustomize, kubernetes, staging, overlay, external-secrets]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/001-external-secret-store.md
  pr: null
files:
  - deployments/k8s/base/kustomization.yaml
  - deployments/k8s/secrets/kustomization.yaml
  - deployments/k8s/overlays/staging/kustomization.yaml
  - deployments/k8s/overlays/staging/namespace.yaml
  - specs/001-phase3-integration/tasks.md
tests:
  - kubectl kustomize deployments/k8s/overlays/staging (12 resources rendered, 271 lines, exit 0)
---

## Prompt

You are working on **CRM Digital FTE Factory — Phase 3 Integration** using Spec-Kit Plus.

## Context

Completed:

* T001, T004–T015 (foundation, migrations, shared libs, secrets, docs)
* External Secrets manifests already exist under:
  deployments/k8s/secrets/

⚠️ Important:
Previous batch implemented identity audit logging — DO NOT modify or remove it.

---

# 🎯 Tasks

## T016 — Kustomize Base

### Objective

Create a **Kustomize base** for all Kubernetes resources.

### Path

deployments/k8s/base/

### Requirements

* Create:

  * kustomization.yaml
* Include:

  * namespace (crm-staging or base-neutral)
  * secrets manifests (from T014)
* Structure:
  base must be reusable across environments

### Rules

* No environment-specific values
* No hardcoded staging/production values

---

## T017 — Staging Overlay

### Objective

Create staging-specific overlay using Kustomize.

### Path

deployments/k8s/overlays/staging/

### Requirements

* Create:

  * kustomization.yaml
* Reference:
  ../../base

### Add:

* namespace: crm-staging
* image tags (dummy ok)
* any staging-specific labels

### Must:

* demonstrate overlay working correctly
* no duplication of base resources

---

## Validation

* Run:
  kubectl kustomize deployments/k8s/overlays/staging
* Output must render all resources correctly

---

## Constraints

* Smallest viable diff
* Do not modify existing YAML unnecessarily
* Follow Kustomize best practices

---

## Deliverables

* base kustomization.yaml
* staging overlay kustomization.yaml
* successful render proof

---

## Final Output Requirement

End your response EXACTLY with:

✅ T016 to T017 completed successfully. Kustomize base and staging overlay configured. Ready for next 3 tasks.

## Response snapshot

**Base — `deployments/k8s/base/kustomization.yaml`**: reusable base declaring `commonLabels` (`app.kubernetes.io/part-of=crm-phase3`, `app.kubernetes.io/managed-by=kustomize`) and a single resource reference `../secrets`. No env-specific values — the base stays namespace-neutral so multiple environments can overlay it.

**Secrets wrapper — `deployments/k8s/secrets/kustomization.yaml`**: thin kustomization over the eight T014 ESO manifests (5 ExternalSecrets + 5 ServiceAccounts + 1 ClusterSecretStore). The `00-namespace.yaml` file is **deliberately excluded** from the Kustomize graph — the `external-secrets` controller namespace is created once by the ESO Helm install and must not be renamed by the overlay's `namespace:` transformer. Documented in a header comment with the direct-apply command.

**Staging overlay — `deployments/k8s/overlays/staging/kustomization.yaml`**:
- `resources: [../../base, namespace.yaml]`
- `namespace: crm-staging` (projected onto all namespaced resources)
- `commonLabels: { app.kubernetes.io/environment: staging, tier: staging }` — appended to (not overriding) base labels
- `images:` block with `newTag: staging-latest` for all 5 services — placeholders CI replaces via `kustomize edit set image` before apply

**Staging namespace — `deployments/k8s/overlays/staging/namespace.yaml`**: the `crm-staging` Namespace lives in the overlay (not the base) because its name is env-specific. Labels mirror the existing `external-secrets` namespace: PSA enforce=audit=warn=restricted.

**Render validation**: `kubectl kustomize deployments/k8s/overlays/staging` (embedded Kustomize v5.0.4 via kubectl v1.30.2) → **exit 0**, 271 lines, **12 resources**: 1 Namespace (`crm-staging`), 5 ServiceAccounts, 1 ClusterSecretStore, 5 ExternalSecrets. No duplication, no resource collisions.

**Known cosmetic quirk**: Kustomize v5's built-in `namespace:` transformer stamps `metadata.namespace: crm-staging` onto the cluster-scoped `ClusterSecretStore`. The K8s API server silently drops namespace on cluster-scoped kinds, so this has no runtime impact. The legacy `configurations:` escape hatch is no longer effective in Kustomize v5 without a transformer plugin build; adding that was judged to exceed "smallest viable diff". Documented inline in the base kustomization.

**Tasks.md**: T016 and T017 flipped to [X] with scope annotations. T016's original wording required Deployment + Service + ConfigMap for each service — those are **deferred**, because the env-wiring + image design arrives with T019–T021, and adding empty stubs now would force churn when that lands. The annotation documents the narrowing.

**No existing YAML modified** — neither the T014 secrets manifests nor the identity audit logger code were touched.

## Outcome

- ✅ Impact: Phase 3 now has a reusable Kustomize root that renders deterministically in CI, with env overrides (namespace, image tags, labels) isolated to the staging overlay. This unblocks the T018 Ingress/cert-manager work and establishes the structural template for the forthcoming prod overlay.
- 🧪 Tests: `kubectl kustomize deployments/k8s/overlays/staging` renders 12 resources cleanly (271 lines, exit 0); manual grep confirms each namespaced resource carries `namespace: crm-staging` and each has `app.kubernetes.io/environment: staging` + `tier: staging` labels.
- 📁 Files: 4 new (2 kustomization.yaml, 1 secrets-dir kustomization.yaml, 1 namespace.yaml), 1 edit (tasks.md annotations).
- 🔁 Next prompts: **T018 NGINX Ingress + cert-manager install and TLS cert issuance for the staging domain**, **T019 NetworkPolicy default-deny + per-service allow-lists**, **T020 HPA resources for the Phase 2 services**.
- 🧠 Reflection: Two Kustomize v5 behaviors caught in validation — (1) security-guarded relative-path resolution prevents referencing files above the kustomization root, forcing the sibling-directory pattern for `../secrets`; (2) the legacy `configurations:` entry is effectively a no-op in v5 without a plugin. Both should be captured in team docs to save the next developer 15–20 minutes of debugging.

## Evaluation notes (flywheel)

- Failure modes observed: (1) initial base referenced individual files via `../secrets/*.yaml` — Kustomize's path-security check rejected this and required a sibling kustomization directory; fix: add a kustomization.yaml inside `deployments/k8s/secrets/`. (2) including the ESO controller namespace in the graph caused the overlay's `namespace:` transformer to rename it to `crm-staging`, colliding with the overlay's own namespace; fix: exclude `00-namespace.yaml` from the secrets wrapper and document direct-apply. (3) attempted `configurations: [kustomizeconfig.yaml]` to mark ClusterSecretStore as cluster-scoped — ineffective in Kustomize v5 without a transformer plugin; reverted, documented as known cosmetic quirk.
- Graders run and results (PASS/FAIL): `kubectl kustomize deployments/k8s/overlays/staging` → PASS (12 resources, exit 0). No app-level deployments or NetworkPolicies in scope for this batch; those arrive with T018–T020.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): add a `deployments/k8s/overlays/prod/` directory mirroring staging but with `namespace: crm-prod`, PSA labels tightened to `enforce=restricted, audit=restricted, warn=restricted`, and real image digests (not tags) — this proves base reusability without a second full PR cycle.
