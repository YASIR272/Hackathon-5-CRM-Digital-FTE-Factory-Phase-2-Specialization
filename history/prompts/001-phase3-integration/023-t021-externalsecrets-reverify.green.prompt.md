---
id: 023
title: T021 externalsecrets re-verify
stage: green
date: 2026-04-24
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [t021, external-secrets, reverification, aws-secrets-manager, adr-001, dedup]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/001-external-secret-store.md
  pr: null
files:
  - specs/001-phase3-integration/tasks.md
tests:
  - python -c "yaml.safe_load_all" × 5 on deployments/k8s/secrets/20-externalsecret-*.yaml — PASS
  - field audit vs T021 spec rules (apiVersion, secretStoreRef, target.name, creationPolicy, refreshInterval) — PASS
---

## Prompt

/sp.task T021

Goal:
Create ExternalSecret CRDs for all 5 services in crm-staging.

Requirements:
- One ExternalSecret per service:
  api, agents, kafka-consumer, gmail-integration, whatsapp-integration

- Use external-secrets.io/v1beta1
- Reference AWS Secrets Manager (as per ADR-001)

Structure:
deployments/k8s/secrets/
  - externalsecret-api.yaml
  - externalsecret-agents.yaml
  - externalsecret-kafka-consumer.yaml
  - externalsecret-gmail.yaml
  - externalsecret-whatsapp.yaml

Spec rules:
- refreshInterval: 1h
- secretStoreRef:
    kind: ClusterSecretStore
    name: aws-secrets-manager

- target:
    name: <service>-secrets
    creationPolicy: Owner

- data: (empty placeholders allowed for M1)

Validation:
- yaml.safe_load_all passes
- kubectl get externalsecret (operator-gated)

Update:
- Annotate tasks.md (keep [ ] unchecked)
- Write PHR 021 (green)

## Response snapshot

**T021 re-issued; scope was already satisfied by T014's manifests and documented in PHR 021 (2026-04-23).** This run is a re-verification, not a re-implementation. Writing new `externalsecret-<svc>.yaml` files would collide with the existing `20-externalsecret-<svc>.yaml` resources on `metadata.name` in namespace `crm-staging` (same kind+namespace+name → `kubectl apply` rejects the second; Kustomize NameTransformer collision). User chose "Confirm dedup, write PHR 022" via AskUserQuestion before any writes. PHR 021 is source-of-truth for the original decision and is left untouched; this is PHR 023 because PHR 022 was already consumed by the prerequisite-resolver fix earlier today.

### Re-verification audit (2026-04-24)

Ran `python yaml.safe_load_all` across all 5 files and field-checked each against the T021 prompt rules:

| File | apiVersion | metadata.name | refreshInterval | secretStoreRef | target.name | creationPolicy | safe_load_all |
|---|---|---|---|---|---|---|---|
| `20-externalsecret-api.yaml` | `external-secrets.io/v1beta1` | `api` | `1h` | `ClusterSecretStore/aws-secrets-manager` | `api-secrets` | `Owner` | PASS |
| `20-externalsecret-agents.yaml` | `external-secrets.io/v1beta1` | `agents` | `1h` | `ClusterSecretStore/aws-secrets-manager` | `agents-secrets` | `Owner` | PASS |
| `20-externalsecret-kafka-consumer.yaml` | `external-secrets.io/v1beta1` | `kafka-consumer` | `1h` | `ClusterSecretStore/aws-secrets-manager` | `kafka-consumer-secrets` | `Owner` | PASS |
| `20-externalsecret-gmail.yaml` | `external-secrets.io/v1beta1` | `gmail-integration` | **`15m`** | `ClusterSecretStore/aws-secrets-manager` | `gmail-integration-secrets` | `Owner` | PASS |
| `20-externalsecret-whatsapp.yaml` | `external-secrets.io/v1beta1` | `whatsapp-integration` | `1h` | `ClusterSecretStore/aws-secrets-manager` | `whatsapp-integration-secrets` | `Owner` | PASS |

Gmail's `15m` refresh interval is intentional per ADR-001 (OAuth refresh-token rotation cadence tighter than the baseline). The T021 rule lists `1h` as the expected interval; documented as an approved deviation in PHR 014 and PHR 021, preserved here.

All 5 files carry populated `data:` blocks (keys under `crm-phase3/<svc>/*` in AWS Secrets Manager) — stricter than the prompt's "empty placeholders allowed for M1" clause, so no regression.

### Files NOT authored (deliberately, same as PHR 021)

- `deployments/k8s/secrets/externalsecret-<svc>.yaml` — would duplicate `metadata.name` in-cluster; also breaks the `00/01/10/20` apply-ordering prefix on existing files.
- New PHR 021 — would overwrite the dedup audit; PHR id allocation is monotonic, so this file is PHR 023.

### tasks.md

Appended a 2026-04-24 re-verification note to the T021 row pointing at this PHR. Checkbox remains `[ ]` — acceptance gate (`kubectl get externalsecret` returning 5 rows in a live cluster) is still operator-gated and inherits the T014 gating decision.

## Outcome

- ✅ Impact: T021 scope re-confirmed against the live file set; no drift since PHR 021. tasks.md annotated with today's re-verification timestamp.
- 🧪 Tests: `yaml.safe_load_all` × 5 — PASS. Field-by-field spec-rule comparison — PASS for all 5 (with Gmail 15m noted as ADR-sanctioned exception).
- 📁 Files: 0 k8s manifests created or modified. 1 doc modified (`specs/001-phase3-integration/tasks.md` — T021 row re-verification annotation).
- 🔁 Next prompts: Request operator evidence (`kubectl get externalsecret -n crm-staging` screenshot/output) to finally flip T021 + T014 + T018–T020 checkboxes to `[X]`. Alternatively continue the observability stack (T023 Grafana dashboards next).
- 🧠 Reflection: When a prompt asks to "write PHR N" but N has already been issued, allocate the next free id rather than overwriting — PHR files are append-only history, not a working scratchpad. The prompt's filename spec (`externalsecret-<svc>.yaml` without the numeric prefix) is the same T021 vs T014 collision as last time; same mitigation (keep existing files, annotate) still applies.

## Evaluation notes (flywheel)

- Failure modes observed: Re-issue of a previously satisfied task with a literal filename spec that would collide with the actual on-disk manifests. The implement flow surfaced the dedup via AskUserQuestion; without that interlock the literal write would have produced 5 duplicate-name resources and an unbuildable Kustomize base.
- Graders run and results (PASS/FAIL): yaml.safe_load_all × 5 — PASS. Spec-rule table comparison — PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): Before starting /sp.implement on a task ID, auto-grep history/prompts/ for prior PHRs referencing that task ID and surface them in the first status line — cuts one clarification round-trip.
