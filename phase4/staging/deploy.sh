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
#   ./deploy.sh --verify-only    # skip render/apply; run health+verify pass only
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
DRY_RUN=0; ASSUME_YES=0; IMAGE_TAG=""; VERIFY_ONLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)     DRY_RUN=1; shift ;;
    --verify-only) VERIFY_ONLY=1; shift ;;
    --yes|-y)      ASSUME_YES=1; shift ;;
    --image-tag)   IMAGE_TAG="${2:-}"; shift 2 ;;
    -h|--help)     grep '^#' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

log()  { echo -e "${BLUE}▶${NC} $*"; }
ok()   { echo -e "${GREEN}✅ $*${NC}"; }
warn() { echo -e "${YELLOW}⚠️  $*${NC}"; }
die()  { echo -e "${RED}❌ $*${NC}" >&2; exit "${2:-1}"; }

# run_verify — post-deploy health pass. Sets VERIFY_FAIL (0 ok / 1 unhealthy).
# Reusable by both the full deploy path and --verify-only. The port-forward is
# cleaned up via trap so an early `set -e` exit never leaks a tunnel process.
run_verify() {
  VERIFY_FAIL=0

  # a. Pods ready
  local not_ready
  not_ready="$(kubectl -n "$NAMESPACE" get pods --no-headers 2>/dev/null \
    | grep -v 'Running\|Completed' || true)"
  if [[ -n "$not_ready" ]]; then
    warn "pods not Ready:"; echo "$not_ready"; VERIFY_FAIL=1
  else
    ok "all pods Running/Completed"
  fi

  # b. API health probes (best-effort via port-forward)
  if kubectl -n "$NAMESPACE" get deploy api >/dev/null 2>&1; then
    log "probing API /readyz"
    local pf_pid=""
    kubectl -n "$NAMESPACE" port-forward deploy/api 18080:8000 >/dev/null 2>&1 &
    pf_pid=$!
    trap '[[ -n "'"$pf_pid"'" ]] && kill '"$pf_pid"' 2>/dev/null || true' RETURN
    sleep 3
    if curl -fsS "http://127.0.0.1:18080/readyz" >/dev/null 2>&1; then
      ok "/readyz → 200"
    else
      warn "/readyz not reachable (check API + DB wiring)"; VERIFY_FAIL=1
    fi
    kill "$pf_pid" 2>/dev/null || true
    trap - RETURN
  fi
}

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
    # Common local cause: Kind node container is up but the host port-proxy
    # broke after a Docker restart. Fix: kind export kubeconfig --name <cluster>.
    echo -e "${YELLOW}  hint: if this is local Kind after a Docker restart, the API port-proxy may be stale —${NC}" >&2
    echo -e "${YELLOW}        run: kind export kubeconfig --name crm-phase3   (or recreate the cluster)${NC}" >&2
    die "no reachable cluster (is kubeconfig set?)" 1
  fi
fi
kubectl kustomize "$OVERLAY_DIR" >/dev/null 2>&1 || die "overlay does not render — fix kustomization first" 2
[[ "$OFFLINE" -eq 1 ]] && ok "kubectl present, overlay renders (cluster offline)" \
                       || ok "kubectl present, cluster reachable, overlay renders"

# ---- 1b. Verify-only short-circuit -----------------------------------------
# Re-run the health pass against what is already deployed, without rendering or
# applying. Useful after a cluster restart to confirm services recovered.
if [[ "$VERIFY_ONLY" -eq 1 ]]; then
  log "Verify-only mode — health pass against ns/$NAMESPACE (no apply)"
  run_verify
  echo "------------------------------------------"
  if [[ "$VERIFY_FAIL" -eq 0 ]]; then
    ok "VERIFY-ONLY HEALTHY — services in ns/$NAMESPACE look good"
    exit 0
  else
    warn "VERIFY-ONLY UNHEALTHY — investigate, or run ./rollback.sh"
    exit 4
  fi
fi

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
  # kubectl diff exit codes: 0 = no diff, 1 = diff present, >1 = real error.
  # `set -e` is temporarily relaxed so we can branch on the code instead of aborting.
  set +e
  kubectl diff -k "$OVERLAY_DIR"; DIFF_RC=$?
  set -e
  case "$DIFF_RC" in
    0) warn "no diff — cluster already matches overlay (nothing to apply)" ;;
    1) echo "   (diff shown above)" ;;
    *) warn "kubectl diff errored (rc=$DIFF_RC) — proceeding to apply, which will surface the real error" ;;
  esac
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
run_verify

# ---- 8. Summary -------------------------------------------------------------
echo "------------------------------------------"
if [[ "$ROLLOUT_FAIL" -eq 0 && "$VERIFY_FAIL" -eq 0 ]]; then
  ok "STAGING DEPLOY HEALTHY — proceed to phase4/testing/e2e-smoke.md"
  exit 0
else
  warn "DEPLOY APPLIED BUT UNHEALTHY — investigate, or run ./rollback.sh"
  exit 4
fi
