#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Run the full Phase 3 unit/integration test suite in one command.
#
# WHY THIS EXISTS: every service ships its own `tests/` package, so a single
# `pytest services/*/tests/` collides on the `tests` module name (18 collection
# errors). The only invocation that works is one directory at a time. This
# script does that, sums the REAL passed/failed/skipped counts, prints one
# summary, and exits non-zero if anything failed — the reusable "full suite"
# entry point.
#
# Matches the CI `unit-tests` job environment: PYTHONPATH=. + OTEL_SDK_DISABLED.
#
# Usage:
#   bash scripts/run-all-tests.sh            # all services
#   bash scripts/run-all-tests.sh -v         # forward extra args to pytest
# ---------------------------------------------------------------------------
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

export PYTHONPATH=.
export OTEL_SDK_DISABLED=true

GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; NC='\033[0m'

SERVICE_DIRS=(
    services/_shared/tests
    services/api/tests
    services/gmail-integration/tests
    services/whatsapp-integration/tests
    services/kafka-consumer/tests
    services/dlq-handler/tests
)

total_passed=0
total_failed=0
total_skipped=0
failed_dirs=()

echo "=========================================="
echo "Phase 3 Integration - Full Test Suite"
echo "=========================================="

for dir in "${SERVICE_DIRS[@]}"; do
    printf '%-40s ' "$dir"
    out="$(python -m pytest "$dir" -q --tb=short -p no:cacheprovider "$@" 2>&1)"
    code=$?
    summary="$(echo "$out" | grep -E '[0-9]+ (passed|failed|error|skipped)' | tail -1)"

    p=$(echo "$summary" | grep -oE '[0-9]+ passed'  | grep -oE '[0-9]+' || echo 0)
    f=$(echo "$summary" | grep -oE '[0-9]+ failed'  | grep -oE '[0-9]+' || echo 0)
    e=$(echo "$summary" | grep -oE '[0-9]+ error'   | grep -oE '[0-9]+' || echo 0)
    s=$(echo "$summary" | grep -oE '[0-9]+ skipped' | grep -oE '[0-9]+' || echo 0)

    total_passed=$((total_passed + p))
    total_failed=$((total_failed + f + e))
    total_skipped=$((total_skipped + s))

    if [ "$code" -ne 0 ] || [ "$((f + e))" -gt 0 ]; then
        echo -e "${RED}FAIL${NC} (${summary})"
        failed_dirs+=("$dir")
        echo "$out" | tail -20
    else
        echo -e "${GREEN}PASS${NC} (${summary})"
    fi
done

echo "=========================================="
echo -e "Passed:  ${GREEN}${total_passed}${NC}"
echo -e "Failed:  ${RED}${total_failed}${NC}"
echo -e "Skipped: ${YELLOW}${total_skipped}${NC}"
echo "=========================================="

if [ "${#failed_dirs[@]}" -gt 0 ]; then
    echo -e "${RED}✗ Failures in: ${failed_dirs[*]}${NC}"
    exit 1
fi
echo -e "${GREEN}✓ All test suites passed${NC}"
exit 0
