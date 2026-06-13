#!/usr/bin/env bash
# Local Validation Script - Phase 3 Integration
# Validates all locally-testable components before staging deployment
#
# NOTE: deliberately NOT using `set -e`. The check() helper is designed to
# TALLY failures and continue so the operator sees a full summary; `set -e`
# would abort the whole run on the first failed required check (and skip the
# summary entirely). We keep `-u` and `pipefail` for the rest.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=========================================="
echo "Phase 3 Integration - Local Validation"
echo "=========================================="
echo ""

CHECKS_PASSED=0
CHECKS_FAILED=0
CHECKS_SKIPPED=0

check() {
    local name="$1"
    local command="$2"
    local required="${3:-true}"

    echo -n "Checking $name... "

    if eval "$command" &>/dev/null; then
        echo -e "${GREEN}PASS${NC}"
        CHECKS_PASSED=$((CHECKS_PASSED + 1))
        return 0
    else
        if [ "$required" = "true" ]; then
            echo -e "${RED}FAIL${NC}"
            CHECKS_FAILED=$((CHECKS_FAILED + 1))
        else
            echo -e "${YELLOW}SKIP${NC}"
            CHECKS_SKIPPED=$((CHECKS_SKIPPED + 1))
        fi
        return 1
    fi
}

# ========== Infrastructure Checks ==========
echo "=== Infrastructure ==="
check "Docker running" "docker ps" true
check "Postgres container" "docker ps --filter name=crm-postgres --filter status=running | grep -q crm-postgres" true
check "Kind cluster" "kubectl get nodes | grep -q crm-phase3" false
echo ""

# ========== Database Checks ==========
echo "=== Database ==="
if docker ps --filter name=crm-postgres --filter status=running | grep -q crm-postgres; then
    check "DB connection" "docker exec crm-postgres psql -U crm_user -d crm_phase2 -c 'SELECT 1' -tA | grep -q 1" true
    check "Migration 002 (processed_messages)" "docker exec crm-postgres psql -U crm_user -d crm_phase2 -c '\dt processed_messages' -tA | grep -q processed_messages" true
    check "Migration 003 (gmail_checkpoints)" "docker exec crm-postgres psql -U crm_user -d crm_phase2 -c '\dt gmail_checkpoints' -tA | grep -q gmail_checkpoints" true
    check "Migration 004 (secret_rotation_log)" "docker exec crm-postgres psql -U crm_user -d crm_phase2 -c '\dt secret_rotation_log' -tA | grep -q secret_rotation_log" true
    check "Migration 005 (pii_access_log)" "docker exec crm-postgres psql -U crm_user -d crm_phase2 -c '\dt pii_access_log' -tA | grep -q pii_access_log" true
    check "Migration 006 (identity resolution)" "docker exec crm-postgres psql -U crm_user -d crm_phase2 -c '\dt customer_identity_decisions' -tA | grep -q customer_identity_decisions" true
    check "Migration 007 (PII encryption)" "docker exec crm-postgres psql -U crm_user -d crm_phase2 -c '\d customers' | grep -q email_enc" true
    check "pgcrypto extension" "docker exec crm-postgres psql -U crm_user -d crm_phase2 -c 'SELECT extname FROM pg_extension WHERE extname='\''pgcrypto'\''' -tA | grep -q pgcrypto" true
else
    echo "Skipping DB checks (Postgres not running)"
fi
echo ""

# ========== PII Encryption At Rest (in-cluster PG, optional) ==========
# Proves the live write-path stores ciphertext, not just that the columns
# exist. Uses the Bitnami POSTGRES_PASSWORD_FILE idiom inside the pod. Optional
# because it needs the Kind cluster + a deployed API that has written ≥1 row.
echo "=== PII Encryption At Rest (in-cluster) ==="
NS="${NS:-crm-staging}"
if kubectl -n "$NS" get pod postgresql-0 &>/dev/null; then
    PII_SQL="SELECT count(*) FROM customers WHERE email IS NULL AND email_enc IS NOT NULL;"
    check "Ciphertext rows present" \
        "[ \"\$(kubectl -n $NS exec postgresql-0 -- sh -c 'PGPASSWORD=\$(cat \$POSTGRES_PASSWORD_FILE) psql -U crm_user -d crm_db -tA -c \"$PII_SQL\"' 2>/dev/null)\" -ge 1 ]" \
        false
else
    echo -e "Checking Ciphertext rows present... ${YELLOW}SKIP${NC} (no in-cluster postgresql-0)"
    CHECKS_SKIPPED=$((CHECKS_SKIPPED + 1))
fi
echo ""

# ========== Code Quality ==========
echo "=== Code Quality ==="
check "Python syntax (api)" "python -m py_compile services/api/main.py services/api/crud.py services/api/config.py" true
check "Python syntax (shared)" "find services/_shared -name '*.py' -exec python -m py_compile {} +" true
check "Python syntax (gmail)" "find services/gmail-integration -name '*.py' -exec python -m py_compile {} +" true
check "Python syntax (whatsapp)" "find services/whatsapp-integration -name '*.py' -exec python -m py_compile {} +" true
check "Python syntax (kafka-consumer)" "find services/kafka-consumer -name '*.py' -exec python -m py_compile {} +" true
check "Python syntax (dlq-handler)" "find services/dlq-handler -name '*.py' -exec python -m py_compile {} +" true
echo ""

# ========== Test Suite ==========
# Each service ships its own `tests/` package, so they MUST be run one dir at a
# time (a combined `pytest services/*/tests/` collides on the `tests` module
# name). We report the REAL passed/skipped count parsed from pytest output
# rather than a hardcoded number that silently drifts.
echo "=== Test Suite ==="
export PYTHONPATH=.
export OTEL_SDK_DISABLED=true

run_test_dir() {
    local label="$1"
    local dir="$2"
    echo -n "Running $label tests... "
    local out
    out="$(python -m pytest "$dir" -q --tb=no -p no:cacheprovider 2>&1)"
    # Last line looks like "282 passed, 2 skipped in 4.3s" or "1 failed, ...".
    local summary
    summary="$(echo "$out" | grep -E '[0-9]+ (passed|failed|error)' | tail -1)"
    if echo "$summary" | grep -qE '(failed|error)'; then
        echo -e "${RED}FAIL${NC} — ${summary}"
        CHECKS_FAILED=$((CHECKS_FAILED + 1))
    else
        echo -e "${GREEN}PASS${NC} — ${summary:-no tests}"
        CHECKS_PASSED=$((CHECKS_PASSED + 1))
    fi
}

run_test_dir "API"                  services/api/tests/
run_test_dir "shared library"       services/_shared/tests/
run_test_dir "Gmail integration"    services/gmail-integration/tests/
run_test_dir "WhatsApp integration" services/whatsapp-integration/tests/
run_test_dir "Kafka consumer"       services/kafka-consumer/tests/
run_test_dir "DLQ handler"          services/dlq-handler/tests/
echo ""

# ========== Kubernetes Manifests ==========
echo "=== Kubernetes Manifests ==="
check "Base kustomization" "kubectl kustomize deployments/k8s/base" true
check "Staging overlay" "kubectl kustomize deployments/k8s/overlays/staging" true
check "Staging-24h overlay" "kubectl kustomize deployments/k8s/overlays/staging-24h" true
check "Local-testing overlay" "kubectl kustomize deployments/k8s/overlays/local-testing" true
check "Prod overlay" "kubectl kustomize deployments/k8s/overlays/prod" false
echo ""

# ========== Phase 4 Staging Tooling ==========
# Lint + offline-render the deploy/smoke scripts, then (optionally, when the
# Kind cluster is reachable) assert the live API contracts proven on 2026-06-07:
# /metrics is served and the smoke suite is green. Live checks are non-required
# so the script still passes on a laptop with no cluster.
echo "=== Phase 4 Staging Tooling ==="
check "deploy.sh lints"   "bash -n phase4/staging/deploy.sh" true
check "rollback.sh lints" "bash -n phase4/staging/rollback.sh" true
check "e2e-smoke.sh lints" "bash -n phase4/testing/e2e-smoke.sh" true
# Capture-then-grep (NOT a pipe into grep -q): grep -q closes the pipe on first
# match, deploy.sh runs `set -e` and dies on SIGPIPE, and this script's `pipefail`
# would then mark a genuine success as FAIL. Also assert "renders >0 resources"
# rather than a brittle hardcoded count (the overlay grows over time).
check "deploy.sh offline dry-run renders" \
    "out=\$(KUBECONFIG=/nonexistent bash phase4/staging/deploy.sh --dry-run 2>&1); echo \"\$out\" | grep -qE 'rendered [0-9]+ resources' && echo \"\$out\" | grep -q 'OFFLINE dry-run complete'" true

# Live API contract checks — require a reachable cluster + deployed api.
# CRITICAL: the whole command runs inside `( ... )` so the trailing `exit $R`
# leaves only the SUBSHELL. `check()` runs `eval "$command"` in the CURRENT
# shell, so a bare `exit` here would terminate the entire validation script
# mid-run (it silently did — the summary, smoke check, and docs checks never
# ran, yet exit code was 0). The subshell also confines the backgrounded
# port-forward's fds so it can't hold the output pipe open.
if kubectl -n "$NS" get deploy api &>/dev/null; then
    check "API /metrics served (Prometheus)" \
        "( kubectl -n $NS port-forward deploy/api 18099:8000 </dev/null >/dev/null 2>&1 & PF=\$!; sleep 3; curl -sL http://127.0.0.1:18099/metrics 2>/dev/null | grep -qE '^# (HELP|TYPE)'; R=\$?; kill \$PF 2>/dev/null; exit \$R )" \
        false
    check "e2e-smoke.sh --pf green (0 fail)" \
        "bash phase4/testing/e2e-smoke.sh --pf --ns $NS >/dev/null 2>&1" \
        false
else
    echo -e "Checking live API contracts... ${YELLOW}SKIP${NC} (no deployed api in $NS)"
    CHECKS_SKIPPED=$((CHECKS_SKIPPED + 2))
fi
echo ""

# ========== Documentation ==========
echo "=== Documentation ==="
check "README.md exists" "[ -f README.md ]" true
check "Phase 3 spec" "[ -f specs/001-phase3-integration/spec.md ]" true
check "Phase 3 plan" "[ -f specs/001-phase3-integration/plan.md ]" true
check "Phase 3 tasks" "[ -f specs/001-phase3-integration/tasks.md ]" true
check "DoD checklist" "[ -f docs/phase3-dod.md ]" true
check "Deployment guide" "[ -f docs/phase3-staging-deployment-guide.md ]" true
check "On-call playbook" "[ -f docs/oncall-playbook.md ]" true
check "24h pre-flight checklist" "[ -f docs/24h-preflight-checklist.md ]" true
check "24h spot-check" "[ -f docs/24h-spotcheck.md ]" true
echo ""

# ========== Constitution Compliance ==========
echo "=== Constitution Compliance ==="
check "Constitution file" "[ -f specs/sp.constitution.md ]" true
check "ADR 001 (external secrets)" "[ -f history/adr/001-external-secret-store.md ]" true
check "ADR 002 (chaos framework)" "[ -f history/adr/002-chaos-framework.md ]" true
echo ""

# ========== Summary ==========
echo "=========================================="
echo "VALIDATION SUMMARY"
echo "=========================================="
echo -e "Passed:  ${GREEN}$CHECKS_PASSED${NC}"
echo -e "Failed:  ${RED}$CHECKS_FAILED${NC}"
echo -e "Skipped: ${YELLOW}$CHECKS_SKIPPED${NC}"
echo ""

if [ $CHECKS_FAILED -eq 0 ]; then
    echo -e "${GREEN}✓ All required checks passed - ready for staging deployment${NC}"
    exit 0
else
    echo -e "${RED}✗ Some checks failed - review errors above${NC}"
    exit 1
fi
