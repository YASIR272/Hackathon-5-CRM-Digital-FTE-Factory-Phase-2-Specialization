# T018 — Ingress + TLS (staging)

Exposes the Phase 2 `api` Service on HTTPS using NGINX Ingress Controller
and cert-manager with Let's Encrypt.

## Files

| File | Purpose |
|---|---|
| `cluster-issuer-staging.yaml` | `ClusterIssuer` pointing at the Let's Encrypt **staging** ACME endpoint. Use first to avoid hitting LE rate limits. Issues certs that browsers will not trust. |
| `cluster-issuer-prod.yaml` | `ClusterIssuer` pointing at Let's Encrypt **production**. Flip to this once HTTP-01 is confirmed working with the staging issuer. |
| `api-ingress.yaml` | `Ingress` for the `api` Service. Host is externalised via a `${STAGING_DOMAIN}` placeholder — substitute at apply time. |

The api `Service` is defined in `deployments/k8s/base/api/service.yaml`
(port 80 → container port `http`/8000).

## Prerequisites

1. A staging cluster is reachable (`kubectl cluster-info` succeeds) — T002.
2. A public DNS A record for the staging domain points at the LoadBalancer IP
   that the NGINX controller will provision.
3. Helm v3 is installed locally.

## Install runbook

All commands run against the current `kubectl` context. Use the staging
context only (`kubectl config current-context` should show the staging
cluster).

### 1. NGINX Ingress Controller

```sh
helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo update

helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
  --namespace ingress-nginx \
  --create-namespace \
  --version 4.11.3 \
  --set controller.service.type=LoadBalancer \
  --set controller.ingressClassResource.default=true \
  --set controller.config.use-forwarded-headers=true \
  --wait
```

Capture the external IP and point the staging DNS record at it:

```sh
kubectl -n ingress-nginx get svc ingress-nginx-controller \
  -o jsonpath='{.status.loadBalancer.ingress[0].ip}'
```

### 2. cert-manager

```sh
helm repo add jetstack https://charts.jetstack.io
helm repo update

helm upgrade --install cert-manager jetstack/cert-manager \
  --namespace cert-manager \
  --create-namespace \
  --version v1.15.3 \
  --set crds.enabled=true \
  --wait
```

Confirm the three controller pods are `Running`:

```sh
kubectl -n cert-manager get pods
```

### 3. ClusterIssuer — staging first

Edit `cluster-issuer-staging.yaml` and replace `ACME_EMAIL` with the team's
ops email (LE sends expiry warnings there), then apply:

```sh
kubectl apply -f deployments/k8s/ingress/cluster-issuer-staging.yaml
kubectl get clusterissuer letsencrypt-staging -o wide
# STATUS should be READY=True within ~30s
```

### 4. Ingress for the api Service

Substitute the staging domain and apply:

```sh
export STAGING_DOMAIN=api.staging.example.com   # real domain
envsubst < deployments/k8s/ingress/api-ingress.yaml | kubectl apply -f -
```

Watch the certificate get issued:

```sh
kubectl -n crm-staging get certificate api-staging-tls -w
# READY should flip to True once the HTTP-01 challenge completes (~1–3 min)
```

### 5. Verify (staging issuer — untrusted cert expected)

```sh
curl -I --resolve "$STAGING_DOMAIN:443:<LB_IP>" -k https://$STAGING_DOMAIN/healthz
# Expect: HTTP/2 200
# -k required because LE staging is NOT trusted by default CA bundles.
```

### 6. Promote to production

Once step 5 is green, patch the Ingress annotation to the prod issuer and
re-apply:

```sh
kubectl apply -f deployments/k8s/ingress/cluster-issuer-prod.yaml
kubectl -n crm-staging annotate ingress api cert-manager.io/cluster-issuer=letsencrypt-prod --overwrite
kubectl -n crm-staging delete secret api-staging-tls   # force re-issuance from prod
```

Re-verify without `-k`:

```sh
curl -I https://$STAGING_DOMAIN/healthz
# Expect: HTTP/2 200 with a browser-trusted cert
```

## Acceptance

- `curl -I https://<staging-domain>/healthz` → `HTTP/2 200`.
- `kubectl -n crm-staging get certificate api-staging-tls` shows `READY=True`
  issued by `letsencrypt-prod`.
- Cert chain validates against the system trust store (no `-k`).

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `Certificate` stuck `READY=False`, event `propagation check failed` | DNS has not propagated to LE's resolver yet | Wait 2–5 minutes and re-check; confirm A record with `dig @8.8.8.8 $STAGING_DOMAIN` |
| `HTTP/2 404` from curl | Host/path mismatch with Ingress rule | Confirm `spec.rules[0].host` matches the DNS name exactly (no trailing dot); confirm `/healthz` is exposed by the api |
| `HTTP/2 503` or `Connection refused` | api Service has no endpoints | `kubectl -n crm-staging get endpoints api` — if empty, the api Deployment is not ready |
| cert-manager logs `too many certificates already issued` | Hit LE **prod** rate limit (50/week/domain) | Always test with the staging ClusterIssuer first; never iterate on prod |
| `challenge` CR stuck pending | LB does not reach the cluster on port 80 | NGINX controller Service must be `LoadBalancer` and the LB's 80 must be open; HTTP-01 requires plaintext port 80 |
| `x509: certificate signed by unknown authority` with `letsencrypt-staging` | Expected — LE staging is not in the system trust store | Use `-k` for staging verification; switch to `letsencrypt-prod` for untrusted-free responses |

## Gate on tasks.md

T018's Acceptance clause is **operator-gated** — it requires a real cluster
+ public DNS. The manifests in this directory are complete; tasks.md T018
remains `[ ]` with a PENDING annotation until an operator runs the runbook
above and captures the `curl -I` output showing `HTTP/2 200` with a valid
cert. See `deployments/k8s/README.md` for the same pattern already applied
to T002/T003.
