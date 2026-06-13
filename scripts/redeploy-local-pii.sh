#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Local Kind redeploy after the PII write-path + readiness-probe batch.
#
# Brings the locally-built API image carrying the encrypted customer write
# path (crud.py), the dual-mode config (config.py), and the /livez + /readyz
# probes (routers/health.py) into the kind-crm-phase3 cluster, applying
# migration 007 first so the encrypted INSERT has its target columns.
#
# Prereqs: Docker Desktop running, `kind` + `kubectl` on PATH, cluster
# `kind-crm-phase3` up with the crm-staging namespace + postgresql deployed
# (the state the 2026-06-02 local Redis batch left behind).
#
# Usage:
#   bash scripts/redeploy-local-pii.sh
# ---------------------------------------------------------------------------
set -euo pipefail

CLUSTER="crm-phase3"
NS="crm-staging"
IMAGE="ghcr.io/crm-phase3/api:latest"   # matches overlays/local-testing/api-deployment.yaml
PG_APP="deploy/api"

echo "==> [1/6] Sanity: Docker + cluster reachable"
docker info >/dev/null
kubectl config use-context "kind-${CLUSTER}"
kubectl get ns "${NS}" >/dev/null

echo "==> [2/6] Build API image from Dockerfile.api-local"
docker build -f Dockerfile.api-local -t "${IMAGE}" .

echo "==> [3/6] Load image into kind"
kind load docker-image "${IMAGE}" --name "${CLUSTER}"

echo "==> [4/6] Apply migration 007 (PII encryption columns) to the local DB"
# pgcrypto + email_enc/phone_enc/name_enc/email_fingerprint + unique index.
# Idempotent: 007.up uses IF NOT EXISTS throughout.
PG_POD="$(kubectl -n "${NS}" get pod -l app.kubernetes.io/name=postgresql \
            -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)"
if [[ -z "${PG_POD}" ]]; then
  PG_POD="$(kubectl -n "${NS}" get pod -l app=postgresql \
              -o jsonpath='{.items[0].metadata.name}')"
fi
kubectl -n "${NS}" exec -i "${PG_POD}" -- \
  psql -U crm_user -d crm_db \
  < database/migrations/007_customers_pii_encryption.up.sql

echo "==> [5/6] Roll out the new overlay (probes + PII env)"
kubectl apply -k deployments/k8s/overlays/local-testing/
kubectl -n "${NS}" rollout restart "${PG_APP}"
kubectl -n "${NS}" rollout status  "${PG_APP}" --timeout=120s

echo "==> [6/6] Smoke: probes + encrypted CRUD round-trip"
kubectl -n "${NS}" run pii-smoke --rm -i --restart=Never --image=curlimages/curl -- \
  sh -c '
    set -e
    BASE=http://api.'"${NS}"'.svc.cluster.local
    echo "-- /livez --";  curl -fsS $BASE/livez;  echo
    echo "-- /readyz --"; curl -fsS $BASE/readyz; echo
    echo "-- create customer --"
    curl -fsS -X POST $BASE/customers/ -H "content-type: application/json" \
      -d "{\"name\":\"PII Smoke\",\"email\":\"pii-smoke@example.com\",\"phone\":\"+1 555 0001\"}"; echo
    echo "-- duplicate (expect 409) --"
    curl -s -o /dev/null -w "%{http_code}\n" -X POST $BASE/customers/ \
      -H "content-type: application/json" \
      -d "{\"name\":\"PII Smoke\",\"email\":\"pii-smoke@example.com\"}"
    echo "-- list (decrypted) --"; curl -fsS "$BASE/customers/?limit=3"; echo
  '

echo "==> Done. Verify the create response shows plaintext email but the row"
echo "    stores ciphertext (kubectl exec into postgres + SELECT email, email_enc)."
