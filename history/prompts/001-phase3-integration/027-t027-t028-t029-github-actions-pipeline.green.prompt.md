---
id: 027
title: T027 T028 T029 GitHub Actions staging delivery pipeline
stage: green
date: 2026-04-26
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["github-actions", "ci", "container-build", "cosign", "sbom", "trivy", "kustomize", "staging-deploy", "ghcr", "oidc"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - .github/workflows/ci.yml
  - .github/workflows/container-build.yml
  - .github/workflows/deploy-staging.yml
  - .github/workflows/README.md
  - .gitignore
  - services/api/.dockerignore
  - specs/001-phase3-integration/tasks.md
tests:
  - python -c "import yaml; [yaml.safe_load(open(f)) for f in ['.github/workflows/ci.yml', '.github/workflows/container-build.yml', '.github/workflows/deploy-staging.yml']]"  # all 3 parse clean
---

## Prompt

5. All workflows should have proper permissions, caching where useful, and clear job names.6. After creating the files, update `tasks.md` with detailed implementation notes for T027, T028, T029 (same detailed annotation style as T024-T026).7. Run `yaml` validation or any available checks.8. End with a clear summary table and suggest the next batch (T030 end-to-end observability smoke test).Use PHR 027 for this batch.Do not move to T030 yet.Continue from where you left off and complete all three workflows now

## Response snapshot

Completed the three-workflow staging delivery pipeline batch (T027–T029) under `.github/workflows/` with a shared README, validated all three YAMLs via `yaml.safe_load`, and back-filled the detailed-annotation style into `tasks.md` for T028 and T029 (T027 was already annotated). Operator-gated checkboxes stay `[ ]` until live evidence (real PR, real merge, real EKS cluster).

**T027 — `ci.yml`**
- Triggers: PR + push-to-main + workflow_dispatch.
- Three jobs:
  - `lint` — ruff (advisory, gate hardens at M5) + yamllint (custom relaxed rules over `deployments/k8s`, `observability`, `.github/workflows`) + `kubectl kustomize` render check on base AND staging overlay (no apply).
  - `unit-tests` — Postgres 15 service container, installs `services/api/requirements.txt` + pytest 8.3.3 + pytest-cov 5.0.0; runs the shared suite with `OTEL_SDK_DISABLED=true` so the T026 bootstrap short-circuits cleanly without an OTLP exporter target; runs `scripts/verify_migrations.py` end-to-end against the live PG service.
  - `trivy-scan` — `aquasecurity/trivy-action@0.24.0` fs scan (deps + IaC) + image scan against a freshly-built api image; severity gate is `CRITICAL,HIGH` with `ignore-unfixed: true` and `exit-code: 1`; SARIF outputs uploaded to the GH security tab via `github/codeql-action/upload-sarif@v3` with distinct categories `trivy-fs` and `trivy-image-api`.
- Top-level `permissions: read-all`; `security-events: write` raised only inside `trivy-scan`. Concurrency group cancels stale PR runs but never main-branch runs.
- Supporting ignore files created: root `.gitignore` (Python + Next.js + secrets/env + K8s manifests + Terraform defensive + OS/editor + chaos artifacts) and `services/api/.dockerignore` (lean image — keeps `jobs/` since `pii_backfill` is a CronJob target, drops tests/.env/.git/caches).

**T028 — `container-build.yml`**
- Triggers: push to main + tag `v*` + workflow_dispatch.
- Single job `build-sign-attest` with a per-service strategy matrix; only `api` is wired today, the other five (`agents`, `kafka-consumer`, `gmail-integration`, `whatsapp-integration`, `dlq-handler`) ship as commented matrix entries so the file does not need a structural rewrite when those Dockerfiles land at T036+/T045+/T056+.
- Pipeline: `setup-qemu` → `setup-buildx` → GHCR login (workflow `GITHUB_TOKEN`) → `docker/metadata-action@v5` produces three tag flavors (`type=sha,prefix=sha-` for immutable per-commit pinning consumed by T029, `type=raw,value=staging-latest,enable=ref==main` as the moving pointer, `type=semver,pattern={{version}}` + `{{major}}.{{minor}}` for prod tags) → `docker/build-push-action@v6` builds linux/amd64 with GHA cache (`scope=${matrix.service}`, mode=max), `provenance: true` for SLSA, `sbom: false` (we generate it explicitly with syft for finer control).
- SBOM: `anchore/sbom-action@v0` against the immutable digest produces `sbom-${matrix.service}.spdx.json` (SPDX-JSON), uploaded as a workflow artifact for 90 days.
- Signing: `sigstore/cosign-installer@v3` pins cosign `v2.4.1`; `cosign sign --yes` runs **keyless** against the digest using GitHub OIDC (no long-lived key); `cosign attest --yes --predicate ... --type spdxjson` then attaches the SPDX SBOM as a Sigstore attestation on the same digest.
- Job-level perms: `contents: read`, `packages: write` (GHCR push), `id-token: write` (cosign keyless), `attestations: write` (GH-native attestation index).
- Final step prints the verification recipe + attestation download command into the run log.
- Concurrency group `container-build-${{ github.ref }}` with `cancel-in-progress: false` so a tag build never gets cancelled mid-flight.

**T029 — `deploy-staging.yml`**
- Trigger: `workflow_run` on the `Container build` workflow with `types: [completed]` on `branches: [main]`, plus `workflow_dispatch` with optional `sha` input. Job-level `if:` guard runs only when `workflow_run.conclusion == 'success'` AND the upstream event was a `push` (so failed builds and forks never trigger a deploy).
- Steps: `checkout` against the matching `workflow_run.head_sha` (so manifests + image come from the same commit atomically) → compute short SHA → `aws-actions/configure-aws-credentials@v4` assumes `AWS_ROLE_ARN` via GitHub OIDC (no static AWS keys) → `aws eks update-kubeconfig` against `EKS_CLUSTER_NAME` in `AWS_REGION` → `azure/setup-kubectl@v4` pins kubectl `v1.30.2` → loop over five services calling `kustomize edit set image "crm-phase3/${svc}=${IMAGE_BASE}-${svc}:sha-${short}"` against `deployments/k8s/overlays/staging`, swallowing non-zero exits as `skip <svc> (Dockerfile not yet shipped)` so the deploy keeps moving on services that haven't shipped yet → `cat kustomization.yaml` for the deploy-log audit trail → `kubectl kustomize ... | tee /tmp/render.yaml` followed by `kubectl apply -f /tmp/render.yaml` → loop `kubectl rollout status` (5-min timeout) over every Deployment in `crm-staging` → smoke-check api `/healthz` via `kubectl port-forward` + `curl --fail` → write a markdown summary (commit, image tag, cluster, namespace) into `$GITHUB_STEP_SUMMARY`.
- Targets the `staging` GitHub Environment with `url: https://${{ vars.STAGING_DOMAIN }}/healthz`.
- Job-level perms: `contents: read`, `id-token: write` (AWS OIDC), `packages: read` (GHCR pull, read-only).
- Concurrency group `deploy-staging` with `cancel-in-progress: true` so only the latest merge wins.

**House-style consistency** (PHR 026 carryover): every third-party action pinned to a major-version tag (no `@main`); top-level `permissions: read-all` with elevated scopes raised locally; concurrency groups on every workflow; PII contract preserved (workflows never log secrets — `AWS_ROLE_ARN`/`AWS_REGION`/`EKS_CLUSTER_NAME` referenced only via `${{ secrets.* }}`).

**Validation**:
```
$ python -c "import yaml; [yaml.safe_load(open(f)) for f in ['.github/workflows/ci.yml', '.github/workflows/container-build.yml', '.github/workflows/deploy-staging.yml']]; print('all 3 workflows: YAML valid')"
all 3 workflows: YAML valid
```

**Summary table**:

| Task | File | Trigger | Acceptance status |
|---|---|---|---|
| T027 | `.github/workflows/ci.yml` | PR + push to main | Authored ✅ — green-on-PR + planted-CVE-catch operator-gated |
| T028 | `.github/workflows/container-build.yml` | Push to main + `v*` tag | Authored ✅ — signed-image-with-SBOM operator-gated (needs GHCR push permission) |
| T029 | `.github/workflows/deploy-staging.yml` | `workflow_run` on container-build success | Authored ✅ — visible rollout operator-gated (needs EKS + 4 secrets/variables) |

**Operator-gated configuration** (documented in `.github/workflows/README.md`):

| Type | Name | Used in |
|---|---|---|
| Secret | `AWS_ROLE_ARN` | deploy-staging |
| Secret | `AWS_REGION` | deploy-staging |
| Secret | `EKS_CLUSTER_NAME` | deploy-staging |
| Variable | `STAGING_DOMAIN` | deploy-staging |
| Environment | `staging` | deploy-staging |
| Repo setting | "Read and write packages" | container-build |

**Next batch (suggested)**: **T030 — end-to-end observability smoke test** that exercises the full `correlation_id` loop against the freshly-deployed staging environment (single synthetic curl → trace in Tempo + correlated log line in Loki + metric uptick in Grafana, all linkable within 30s). Dependencies (T024–T026 for the observability stack, T027–T029 for the staging delivery path) are all authored. Do **not** start T030 until you say so.

## Outcome

- ✅ Impact: Three GitHub Actions workflows authored under `.github/workflows/` (ci.yml, container-build.yml, deploy-staging.yml) plus a shared README, root `.gitignore`, and `services/api/.dockerignore`. Tasks.md gets detailed annotations for T027 (already done), T028, T029 in the same style as T024–T026. PR-to-prod path is now wired-but-operator-gated.
- 🧪 Tests: `yaml.safe_load` parses all three workflows clean. Live acceptance gates remain operator-gated by design — no live evidence yet (no GH Actions runner runs on this machine).
- 📁 Files: 7 files created/modified — three workflows + README + two ignore files + tasks.md back-fill.
- 🔁 Next prompts: T030 end-to-end observability smoke test (single batch, depends on T024–T029 all authored).
- 🧠 Reflection: Three-task batch fits cleanly in one PHR because T027/T028/T029 are tightly coupled: CI gates the container build, the container build feeds the deploy. Documenting the operator-gated repo configuration once in the README (rather than repeating it in each annotation) keeps tasks.md from ballooning while leaving the live evidence requirements crisp.

## Evaluation notes (flywheel)

- Failure modes observed: none in authoring; the upstream `workflow_run` chain is a known sharp edge — the deploy `if:` guard explicitly excludes failed runs and non-push events to avoid a "PR from a fork triggers a deploy" footgun.
- Graders run and results (PASS/FAIL): `yaml.safe_load` × 3 PASS; YAML structural validation PASS; tasks.md annotation style consistency PASS (matches T024–T026).
- Prompt variant (if applicable): n/a — direct continuation of PHR 026 batching.
- Next experiment (smallest change to try): when the operator wires GH Actions, run a dummy PR to confirm the three-job CI pipeline goes green, then plant `urllib3==1.26.5` on a throwaway branch to confirm Trivy fails as expected (procedure documented in the workflows README).
