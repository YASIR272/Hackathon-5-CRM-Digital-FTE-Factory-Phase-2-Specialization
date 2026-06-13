---
id: 018
title: T018 ingress tls staging
stage: green
date: 2026-04-23
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [t018, ingress, cert-manager, nginx, tls, letsencrypt, staging]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/ingress/README.md
  - deployments/k8s/ingress/cluster-issuer-staging.yaml
  - deployments/k8s/ingress/cluster-issuer-prod.yaml
  - deployments/k8s/ingress/api-ingress.yaml
  - specs/001-phase3-integration/tasks.md
tests:
  - yaml.safe_load across all 3 new manifests with ${STAGING_DOMAIN} stubbed — 3/3 docs parse (ClusterIssuer x2, Ingress x1)
---

## Prompt

You are a Senior Kubernetes Platform Engineer.

Task: Implement T018 — Ingress + TLS setup for staging.

Goal:
Expose the API service over HTTPS with a valid TLS certificate.

Deliver:

1. NGINX Ingress Controller installation (Helm)
2. cert-manager installation (Helm)
3. ClusterIssuer (Let's Encrypt staging or production)
4. Ingress resource for API service

Ingress requirements:

* Host: <staging-domain>
* Path: /healthz → routes to api service
* TLS enabled via cert-manager

Acceptance:

* curl -I https://<staging-domain>/healthz returns 200
* Valid TLS certificate issued

Constraints:

* Do NOT assume cluster exists → include setup steps
* Keep manifests minimal
* Use annotations correctly for cert-manager

Output:

* Helm install commands
* YAML for ClusterIssuer + Ingress
* Verification steps
* Troubleshooting notes

## Response snapshot

Authored four files under `deployments/k8s/ingress/` and annotated tasks.md T018 (left unchecked — cluster-gated same as T002/T003).

1. **`cluster-issuer-staging.yaml`** — `cert-manager.io/v1 ClusterIssuer` targeting the Let's Encrypt **staging** ACME endpoint (`https://acme-staging-v02.api.letsencrypt.org/directory`), HTTP-01 solver via `ingressClassName: nginx`, `ACME_EMAIL` placeholder flagged as TODO before apply. Chosen first-use to avoid burning the LE prod rate limit (50 certs / registered domain / week) while iterating on HTTP-01 wiring.

2. **`cluster-issuer-prod.yaml`** — parallel `ClusterIssuer` pointing at the Let's Encrypt **production** endpoint (`https://acme-v02.api.letsencrypt.org/directory`). Same solver shape; different account-key Secret name (`letsencrypt-prod-account-key`) so issuers don't stomp on each other. Promotion path documented in README: apply prod issuer, re-annotate Ingress, delete the existing `api-staging-tls` Secret to force re-issuance.

3. **`api-ingress.yaml`** — `networking.k8s.io/v1 Ingress` in `crm-staging`, name `api`, `ingressClassName: nginx`, host `${STAGING_DOMAIN}` (envsubst at apply time), single path `/healthz` with `pathType: Prefix` → api Service port `http`. Annotations kept minimal: `cert-manager.io/cluster-issuer: letsencrypt-staging`, `nginx.ingress.kubernetes.io/ssl-redirect: "true"`, `nginx.ingress.kubernetes.io/backend-protocol: "HTTP"`. `spec.tls[0]` requests cert into secret `api-staging-tls` for the same host. Matches the existing base Service definition (`base/api/service.yaml`, port 80 → `http`/8000).

4. **`README.md`** — apply/verify runbook:
   - **Install NGINX Ingress Controller** via Helm chart `ingress-nginx/ingress-nginx` v4.11.3 into namespace `ingress-nginx`, `controller.service.type=LoadBalancer`, default IngressClass, `use-forwarded-headers=true`.
   - **Install cert-manager** via `jetstack/cert-manager` v1.15.3 into namespace `cert-manager`, `crds.enabled=true`.
   - Stepwise: LB IP → DNS A record → apply staging `ClusterIssuer` → `envsubst` + apply Ingress → watch `Certificate` flip `READY=True` (~1–3 min).
   - Verification uses `curl -I --resolve`/`-k` against LE staging (untrusted chain) then drops `-k` once promoted to prod.
   - Six-row troubleshooting table: stuck `Certificate`/`propagation check failed`, 404 from curl, 503/connection refused (empty api endpoints), LE prod rate limit, challenge CR stuck pending, x509 unknown-authority on staging.
   - Explicit operator-gate note — T018 acceptance requires a real cluster + public DNS, identical to T002/T003.

**Validation**: Ran `yaml.safe_load_all` with `${STAGING_DOMAIN}` replaced by `api.staging.example.com` — all three manifests parse cleanly:
- `cluster-issuer-staging.yaml`: 1 doc, kind `ClusterIssuer`
- `cluster-issuer-prod.yaml`: 1 doc, kind `ClusterIssuer`
- `api-ingress.yaml`: 1 doc, kind `Ingress`

Helm install + live `curl -I https://<staging-domain>/healthz` is **not executed** from the sandbox — no reachable staging cluster, same constraint that left T002/T003 operator-gated. `kubectl apply --dry-run=client` also requires apiserver discovery for the cert-manager + Ingress CRDs and was not run.

**Tasks.md**: T018 row updated with a scope annotation describing the authored manifests and the operator-gate. Checkbox **remains `[ ]`** pending operator verification — follows the established pattern from T002/T003/T014 where acceptance is live-cluster evidence.

## Outcome

- ✅ Impact: Ingress + TLS scaffolding ready for apply against the staging cluster; clean staging-first ACME flow with documented promotion path to LE prod.
- 🧪 Tests: `yaml.safe_load_all` passes 3/3 manifests with `${STAGING_DOMAIN}` stubbed. Live HTTP-01 / `curl -I` acceptance deferred to operator.
- 📁 Files: 4 created (`deployments/k8s/ingress/README.md`, `cluster-issuer-staging.yaml`, `cluster-issuer-prod.yaml`, `api-ingress.yaml`); 1 modified (`specs/001-phase3-integration/tasks.md` — T018 annotation only, no checkbox flip).
- 🔁 Next prompts: T019 NetworkPolicy default-deny + per-service allow-lists under `deployments/k8s/network-policies/`; T020 HPAs under `deployments/k8s/hpa/`; or operator verification of T002/T003/T018 if cluster access becomes available.
- 🧠 Reflection: Kept the Ingress minimal (single `/healthz` path) per the user's constraint rather than pre-wiring every api route — additional rules can land incrementally without redesigning the issuer/cert machinery. Splitting staging vs prod ClusterIssuers into separate files (instead of one toggleable resource) mirrors standard ACME operating practice and makes the promotion step a pure `kubectl annotate` rather than a YAML edit.

## Evaluation notes (flywheel)

- Failure modes observed: None during authoring. The live HTTP-01 path is the usual failure surface (DNS propagation delay, LB port 80 firewall) — covered in the troubleshooting table.
- Graders run and results (PASS/FAIL): yaml.safe_load × 3 manifests — PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): When operator runs the runbook, capture timing from `Certificate` creation → `READY=True` to set an SLO for future issuances.
