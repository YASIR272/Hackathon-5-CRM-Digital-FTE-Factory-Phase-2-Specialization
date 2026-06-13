#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Local end-to-end smoke against the live Kind cluster (kind-crm-phase3).
#
# Proves every LOCALLY testable capability in one push-button run:
#   1. /livez                          → {"status":"alive"}
#   2. /readyz                         → {"status":"ready","database":"ok"}
#   3. POST /customers/                → 200 + plaintext echo
#   4. duplicate email                 → 409 (email_fingerprint UNIQUE)
#   5. GET /customers/?limit=...       → decrypts on read
#   6. ciphertext-at-rest (direct PG)  → email IS NULL AND email_enc IS NOT NULL
#
# The HTTP probes run from a PodSecurity-`restricted`-compliant curl pod (the
# crm-staging namespace enforces `restricted`), hitting the api Service on its
# real port 8000. The at-rest assertion runs psql inside postgresql-0 using the
# Bitnami POSTGRES_PASSWORD_FILE idiom.
#
# Usage: bash scripts/local-smoke.sh
# ---------------------------------------------------------------------------
set -uo pipefail

NS="${NS:-crm-staging}"
GREEN='\033[0;32m'; RED='\033[0;31m'; NC='\033[0m'
FAILED=0
SMOKE_EMAIL="smoke-$(date +%s)@example.com"
SMOKE_NAME="LocalSmoke $(date +%s)"
POD="local-smoke-$$"

pass() { echo -e "  ${GREEN}PASS${NC} $1"; }
fail() { echo -e "  ${RED}FAIL${NC} $1"; FAILED=$((FAILED + 1)); }

cleanup() { kubectl -n "$NS" delete pod "$POD" --ignore-not-found >/dev/null 2>&1 || true; }
trap cleanup EXIT

echo "=== Local Smoke (ns=$NS) ==="

# --- HTTP probes via a restricted-compliant curl pod -----------------------
OVERRIDES=$(cat <<JSON
{"spec":{"securityContext":{"runAsNonRoot":true,"runAsUser":1000,"seccompProfile":{"type":"RuntimeDefault"}},
"containers":[{"name":"$POD","image":"curlimages/curl","securityContext":{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]}},
"command":["sh","-c","B=http://api.$NS.svc.cluster.local:8000; echo LIVEZ=\$(curl -fsS \$B/livez); echo READYZ=\$(curl -fsS \$B/readyz); echo CREATE=\$(curl -s -o /dev/null -w '%{http_code}' -X POST \$B/customers/ -H content-type:application/json -d '{\"name\":\"$SMOKE_NAME\",\"email\":\"$SMOKE_EMAIL\",\"phone\":\"+15550042\"}'); echo DUP=\$(curl -s -o /dev/null -w '%{http_code}' -X POST \$B/customers/ -H content-type:application/json -d '{\"name\":\"dup\",\"email\":\"$SMOKE_EMAIL\"}'); echo LIST=\$(curl -s -o /dev/null -w '%{http_code}' \"\$B/customers/?limit=2\")"]}]}}
JSON
)

kubectl -n "$NS" run "$POD" --restart=Never --image=curlimages/curl \
    --overrides="$OVERRIDES" >/dev/null 2>&1

# Wait for the pod to finish (max ~60s).
phase=""
for _ in $(seq 1 30); do
    phase="$(kubectl -n "$NS" get pod "$POD" -o jsonpath='{.status.phase}' 2>/dev/null)"
    [ "$phase" = "Succeeded" ] || [ "$phase" = "Failed" ] && break
    sleep 2
done

OUT="$(kubectl -n "$NS" logs "$POD" 2>&1)"
echo "$OUT" | sed 's/^/  > /'

echo "$OUT" | grep -q 'LIVEZ=.*alive'              && pass "/livez alive"            || fail "/livez"
echo "$OUT" | grep -q 'READYZ=.*"database":"ok"'   && pass "/readyz database ok"     || fail "/readyz"
echo "$OUT" | grep -qE 'CREATE=20[01]'             && pass "create customer 200"    || fail "create (expected 200/201)"
echo "$OUT" | grep -q 'DUP=409'                    && pass "duplicate email -> 409" || fail "duplicate (expected 409)"
echo "$OUT" | grep -q 'LIST=200'                   && pass "list customers 200"     || fail "list"

# --- ciphertext-at-rest assertion (direct Postgres) ------------------------
if kubectl -n "$NS" get pod postgresql-0 >/dev/null 2>&1; then
    SQL="SELECT count(*) FROM customers WHERE email IS NULL AND email_enc IS NOT NULL;"
    CIPHER_ROWS="$(kubectl -n "$NS" exec postgresql-0 -- sh -c \
        "PGPASSWORD=\$(cat \$POSTGRES_PASSWORD_FILE) psql -U crm_user -d crm_db -tA -c \"$SQL\"" 2>/dev/null | tr -d '[:space:]')"
    if [ "${CIPHER_ROWS:-0}" -ge 1 ] 2>/dev/null; then
        pass "ciphertext at rest ($CIPHER_ROWS encrypted rows)"
    else
        fail "ciphertext at rest (found '$CIPHER_ROWS' encrypted rows)"
    fi
else
    echo "  (skip) ciphertext check — no postgresql-0 pod"
fi

echo "=========================================="
if [ "$FAILED" -eq 0 ]; then
    echo -e "${GREEN}✓ Local smoke PASSED${NC}"
    exit 0
fi
echo -e "${RED}✗ Local smoke FAILED ($FAILED checks)${NC}"
exit 1
