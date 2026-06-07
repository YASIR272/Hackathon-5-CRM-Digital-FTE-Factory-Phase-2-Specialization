#!/usr/bin/env bash
# Phase 4 — Staging Deploy Script
#
# Idempotent deploy for the crm-staging environment. Renders the Phase 4
# staging overlay (which composes the Phase 3 base), shows a diff, applies,
# waits for rollout, and runs a post-deploy verification pass.
#
# Pipeline:  preflight → render → diff → apply → wait → verify
#
# Usage:
#   ./deploy.sh                  # full deploy with confirmation
#   ./deploy.sh --dry-run        # render + diff only, no apply
#   ./deploy.sh --yes            # skip the apply confirmation prompt
#   ./deploy.sh --image-tag <t>  # pin image tag before apply (CI path)
#
# Exit codes: 0 ok · 1 preflight fail · 2 render fail · 3 apply fail · 4 verify fail
#
# Style note: we DO use `set -e` here (unlike local-validation.sh) because a
# deploy must abort on the first hard failure — half-applied state is worse
# than a clean stop. Verification failures are tallied, not fatal to the run,
# so the operator sees the full health picture before deciding to rollback.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
OVERLAY_DIR="$SCRIPT_DIR"
cd "$PROJECT_ROOT"

# ---- Config (overridable via env) -------------------------------------------
NAMESPACE="${NAMESPACE:-crm-staging}"
ROLLOUT_TIMEOUT="${ROLLOUT_TIMEOUT:-180s}"
SERVICES=(api agents kafka-consumer gmail-integration whatsapp-integration web-form dlq-handler)

GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

# ---- Args -------------------------------------------------------------------
DRY_RUN=0; ASSUME_YES=0; IMAGE_TAG=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)   DRY_RUN=1; shift ;;
    --yes|-y)    ASSUME_YES=1; shift ;;
    --image-tag) IMAGE_TAG="${2:-}"; shift 2 ;;
    -h|--help)   grep '^#' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

log()  { echo -e "${BLUE}▶${NC} $*"; }
ok()   { echo -e "${GREEN}✅ $*${NC}"; }
warn() { echo -e "${YELLOW}⚠️  $*${NC}"; }
die()  { echo -e "${RED}❌ $*${NC}" >&2; exit "${2:-1}"; }

echo "=========================================="
echo "Phase 4 — Staging Deploy (ns: $NAMESPACE)"
echo "=========================================="

# ---- 1. Preflight -----------------------------------------------------------
# OFFLINE indicates no reachable cluster. In --dry-run that is fine: we still
# render + show what WOULD diff. In a real apply it is fatal.
log "Preflight checks"
OFFLINE=0
command -v kubectl >/dev/null || die "kubectl not found" 1
if ! kubectl cluster-info >/dev/null 2>&1; then
  if [[ "$DRY_RUN" -eq 1 ]]; then
    OFFLINE=1
    warn "no reachable cluster — running OFFLINE dry-run (render only, no live diff)"
  else
    die "no reachable cluster (is kubeconfig set?)" 1
  fi
fi
kubectl kustomize "$OVERLAY_DIR" >/dev/null 2>&1 || die "overlay does not render — fix kustomization first" 2
[[ "$OFFLINE" -eq 1 ]] && ok "kubectl present, overlay renders (cluster offline)" \
                       || ok "kubectl present, cluster reachable, overlay renders"

# ---- 2. Pin image tag (CI path) --------------------------------------------
if [[ -n "$IMAGE_TAG" ]]; then
  log "Pinning image tag: $IMAGE_TAG"
  ( cd "$OVERLAY_DIR"
    for img in crm-phase3/api crm-phase3/agents crm-phase3/kafka-consumer \
               crm-phase3/gmail-integration crm-phase3/whatsapp-integration; do
      kustomize edit set image "${img}=${img}:${IMAGE_TAG}" 2>/dev/null \
        || warn "could not pin $img (kustomize CLI missing?) — using overlay default"
    done )
fi

# ---- 3. Render --------------------------------------------------------------
log "Rendering overlay"
RENDER="$(kubectl kustomize "$OVERLAY_DIR")" || die "render failed" 2
echo "$RENDER" | grep -c 'kind:' | xargs -I{} echo "   rendered {} resources"

# ---- 4. Diff ----------------------------------------------------------------
if [[ "$OFFLINE" -eq 1 ]]; then
  warn "skipping live diff (offline). Rendered resource kinds:"
  echo "$RENDER" | grep -E '^kind:' | sort | uniq -c | sed 's/^/   /'
else
  log "Diff against live cluster"
  if kubectl diff -k "$OVERLAY_DIR" 2>/dev/null; then
    warn "no diff — cluster already matches overlay (nothing to apply)"
  else
    echo "   (diff shown above)"
  fi
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  [[ "$OFFLINE" -eq 1 ]] && ok "OFFLINE dry-run complete — manifests render; run again with a cluster for a live diff" \
                         || ok "Dry-run complete — no changes applied"
  exit 0
fi

# ---- 5. Confirm + Apply -----------------------------------------------------
# Show the active context BEFORE applying — the cheapest guard against the
# classic "deployed to the wrong cluster" incident.
KCTX="$(kubectl config current-context 2>/dev/null || echo unknown)"
warn "Target context: ${KCTX}  →  namespace: ${NAMESPACE}"
if [[ "$ASSUME_YES" -ne 1 ]]; then
  read -r -p "Apply to context '${KCTX}' / ns '${NAMESPACE}'? [y/N] " ans
  [[ "$ans" =~ ^[Yy]$ ]] || die "aborted by operator" 0
fi

# Audit trail: every apply is logged to a timestamped file.
APPLY_LOG="${SCRIPT_DIR}/deploy-$(date -u +%Y%m%dT%H%M%SZ 2>/dev/null || echo run).log"
log "Applying overlay (audit log: $APPLY_LOG)"
echo "# context=$KCTX ns=$NAMESPACE tag=${IMAGE_TAG:-overlay-default}" > "$APPLY_LOG"
echo "$RENDER" | kubectl apply -f - 2>&1 | tee -a "$APPLY_LOG" || die "kubectl apply failed" 3
ok "Manifests applied"

# ---- 6. Wait for rollout ----------------------------------------------------
log "Waiting for rollouts (timeout: $ROLLOUT_TIMEOUT)"
ROLLOUT_FAIL=0
for svc in "${SERVICES[@]}"; do
  if kubectl -n "$NAMESPACE" get deploy "$svc" >/dev/null 2>&1; then
    if kubectl -n "$NAMESPACE" rollout status deploy "$svc" --timeout="$ROLLOUT_TIMEOUT"; then
      ok "rollout: $svc"
    else
      warn "rollout did NOT complete: $svc"; ROLLOUT_FAIL=1
    fi
  else
    warn "deployment not found (skipped): $svc"
  fi
done

# ---- 7. Verify --------------------------------------------------------------
log "Post-deploy verification"
VERIFY_FAIL=0

# 7a. Pods ready
NOT_READY="$(kubectl -n "$NAMESPACE" get pods --no-headers 2>/dev/null \
  | grep -v 'Running\|Completed' || true)"
if [[ -n "$NOT_READY" ]]; then
  warn "pods not Ready:"; echo "$NOT_READY"; VERIFY_FAIL=1
else
  ok "all pods Running/Completed"
fi

# 7b. API health probes (best-effort via port-forward)
if kubectl -n "$NAMESPACE" get deploy api >/dev/null 2>&1; then
  log "probing API /readyz"
  kubectl -n "$NAMESPACE" port-forward deploy/api 18080:8000 >/dev/null 2>&1 &
  PF_PID=$!; sleep 3
  if curl -fsS "http://127.0.0.1:18080/readyz" >/dev/null 2>&1; then
    ok "/readyz → 200"
  else
    warn "/readyz not reachable (check API + DB wiring)"; VERIFY_FAIL=1
  fi
  kill "$PF_PID" 2>/dev/null || true
fi

# ---- 8. Summary -------------------------------------------------------------
echo "------------------------------------------"
if [[ "$ROLLOUT_FAIL" -eq 0 && "$VERIFY_FAIL" -eq 0 ]]; then
  ok "STAGING DEPLOY HEALTHY — proceed to phase4/testing/e2e-smoke.md"
  exit 0
else
  warn "DEPLOY APPLIED BUT UNHEALTHY — investigate, or run ./rollback.sh"
  exit 4
fi
