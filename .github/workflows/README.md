# GitHub Actions workflows (T027–T029)

Three workflows form the staging delivery pipeline for `crm-phase3`.

## Pipeline diagram

```
PR opened ──► ci.yml (lint + tests + Trivy)
                   │
                   ▼ (must be green)
PR merged to main ──► container-build.yml (build + cosign sign + SBOM)
                              │
                              ▼ (workflow_run: completed)
                         deploy-staging.yml (kustomize edit + apply + rollout)
                              │
                              ▼
                         crm-staging namespace updated
```

## Files

| File | Trigger | Purpose |
|---|---|---|
| `ci.yml` | PR + push to main + manual | Three jobs: `lint` (ruff + yamllint + kustomize render), `unit-tests` (shared suite + migration verifier against a Postgres 15 service container), `trivy-scan` (fs + image, severity gate fails on CRITICAL/HIGH, SARIF uploaded to the GH security tab). |
| `container-build.yml` | push to main + tag `v*` + manual | Matrix-shaped build per service (only `api` wired today; commented placeholders for the other 5 services). Pushes to GHCR with tags `sha-<short>` + `staging-latest` (on main) + semver (on tag). Signs keyless via cosign + GitHub OIDC; attaches SPDX-JSON SBOM as a cosign attestation; uploads SBOM as a workflow artifact (90-day retention). |
| `deploy-staging.yml` | `workflow_run` on container-build success + manual | AWS OIDC → `aws eks update-kubeconfig` → `kustomize edit set image` to pin `sha-<short>` → `kubectl apply -k overlays/staging` → `kubectl rollout status` per Deployment with 5-min timeout → `/healthz` smoke check via port-forward. Targets the `staging` GitHub Environment. |

## Required repo configuration

These are **operator-gated** — workflows ship "ready for the operator to wire" rather than pre-configured.

| Type | Name | Where used |
|---|---|---|
| Secret | `AWS_ROLE_ARN` | `deploy-staging.yml` — IAM role assumable via the GH OIDC provider. |
| Secret | `AWS_REGION` | `deploy-staging.yml` — staging EKS region (e.g., `us-east-1`). |
| Secret | `EKS_CLUSTER_NAME` | `deploy-staging.yml` — staging EKS cluster name. |
| Variable | `STAGING_DOMAIN` | `deploy-staging.yml` — used in the GitHub Environment URL. |
| Environment | `staging` | `deploy-staging.yml` — gate the deploy with required reviewers if desired. |
| Repo setting | "Read and write packages" | `container-build.yml` — needed for GHCR push. |
| Permissions | `id-token: write` | Both build + deploy workflows — keyless cosign + AWS OIDC. |

## Verification recipes

### CI green on a dummy PR (T027 acceptance)

1. Open a trivial PR.
2. Confirm all three jobs in the `CI` workflow finish ✅.
3. Plant a known CVE in a test branch (e.g. pin `urllib3==1.26.5` in `services/api/requirements.txt`) and confirm `trivy-scan` fails with the expected CVE in the SARIF upload.

### Signed image with SBOM (T028 acceptance)

```sh
DIGEST=$(crane digest ghcr.io/<org>/crm-phase3-api:staging-latest)

cosign verify \
  --certificate-identity-regexp 'https://github.com/<org>/<repo>/.+' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/<org>/crm-phase3-api@${DIGEST}
# Expect: signature-verified output with the GH workflow ref.

cosign download attestation \
  --predicate-type=https://spdx.dev/Document \
  ghcr.io/<org>/crm-phase3-api@${DIGEST} \
  | jq -r '.payload' | base64 -d | jq '.predicate.SPDXID'
# Expect: an SPDX document with packages.
```

### Visible rollout in crm-staging (T029 acceptance)

```sh
# After a merge to main, watch the workflow chain:
gh run watch --exit-status

# Then on a workstation with cluster context:
kubectl -n crm-staging rollout status deploy/api --timeout=5m
kubectl -n crm-staging get deploy -o wide \
  | awk '{print $1, $7}'   # name, current image
```

## House-style notes

- Every third-party action is pinned to a major-version tag (`@v4` / `@0.24.0` / `@v3` etc.), not `@main`. When a dependabot PR bumps a version, review and merge — do not auto-merge.
- Top-level `permissions: read-all`; jobs that need elevated scope (`security-events: write`, `packages: write`, `id-token: write`) raise it locally.
- All workflows have `concurrency` groups so stale runs are cancelled. The deploy workflow's `cancel-in-progress: true` is intentional — only the latest merge wins.
- Trivy severity gate: **CRITICAL/HIGH fail the job**, MEDIUM/LOW are advisory. Toughen at M5 if needed.
- `OTEL_SDK_DISABLED=true` is set during `unit-tests` so the bootstrap module short-circuits cleanly without an OTLP exporter target — see PHR 026.

## Open follow-ups

- T030 ✅ shipped 2026-04-26 as a stdlib-only CLI runner at `tests/e2e/obs_smoke/smoke.py` (plus a pytest wrapper gated on `OBS_SMOKE_LIVE=1` so this CI's `unit-tests` job stays green). Run after a staging deploy with port-forwards to api:8080 + tempo:3200 + loki:3100 + prom:9090, or pass explicit URLs via env vars / flags. See `tests/e2e/obs_smoke/README.md` for the full operator runbook. Flipping its acceptance gate green closes the operator-gated acceptance for T022/T023/T024/T025/T026 + T029 in one shot.
- Once gmail-integration / whatsapp-integration / kafka-consumer Dockerfiles ship (T036+, T045+, T056+), uncomment the matrix entries in `container-build.yml`.
- Add a Trivy ignore-file (`.trivyignore`) only when a known-safe finding triggers a false positive — never blanket-ignore.
- Promotion path to prod is intentionally NOT wired yet — that arrives with M7 and an explicit ADR.
