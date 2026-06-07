#!/usr/bin/env bash
# Phase 4 — Staging Rollback Script
#
# One-command rollback of all Phase 3 deployments in crm-staging to their
# previous revision. Used when deploy.sh reports UNHEALTHY or smoke fails.
#
# Usage:
#   ./rollback.sh           # rollback all services one revision
#   ./rollback.sh api       # rollback a single service
#   ./rollback.sh --to 5    # rollback all to a specific revision number
#
# Exit codes: 0 ok · 1 precondition fail · 3 rollback fail

set -euo pipefail
NAMESPACE="${NAMESPACE:-crm-staging}"
SERVICES=(api agents kafka-consumer gmail-integration whatsapp-integration web-form dlq-handler)
GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; NC='\033[0m'

command -v kubectl >/dev/null || { echo -e "${RED}kubectl not found${NC}"; exit 1; }
kubectl cluster-info >/dev/null 2>&1 || { echo -e "${RED}no reachable cluster${NC}"; exit 1; }

TO_REV=""
if [[ "${1:-}" == "--to" ]]; then TO_REV="${2:-}"; shift 2; fi
[[ $# -gt 0 ]] && SERVICES=("$@")

echo "=========================================="
echo "Phase 4 — Staging Rollback (ns: $NAMESPACE)"
echo "=========================================="

FAIL=0
for svc in "${SERVICES[@]}"; do
  kubectl -n "$NAMESPACE" get deploy "$svc" >/dev/null 2>&1 || { echo -e "${YELLOW}skip (not found): $svc${NC}"; continue; }
  if [[ -n "$TO_REV" ]]; then
    kubectl -n "$NAMESPACE" rollout undo deploy "$svc" --to-revision="$TO_REV" || FAIL=1
  else
    kubectl -n "$NAMESPACE" rollout undo deploy "$svc" || FAIL=1
  fi
  kubectl -n "$NAMESPACE" rollout status deploy "$svc" --timeout=120s || FAIL=1
  echo -e "${GREEN}↩ rolled back: $svc${NC}"
done

if [[ "$FAIL" -eq 0 ]]; then
  echo -e "${GREEN}✅ Rollback complete — re-run e2e-smoke.md to confirm${NC}"; exit 0
else
  echo -e "${RED}❌ Rollback hit errors — manual intervention required${NC}"; exit 3
fi
