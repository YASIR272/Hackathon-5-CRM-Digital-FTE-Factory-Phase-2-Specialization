#!/usr/bin/env bash
# Guard: the staging overlay vendors database SQL under
# deployments/k8s/overlays/staging/sql/ because kustomize's load restrictor
# forbids reading files above the overlay dir. This script fails (exit 1) if the
# vendored copies drift from the canonical files under database/. Wire it into CI
# next to the manifest-render check.
#
# Usage: ./scripts/check-staging-sql-drift.sh   (run from repo root or anywhere)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENDOR="$ROOT/deployments/k8s/overlays/staging/sql"
DRIFT=0

check() {  # check <canonical> <vendored>
  if ! diff -q "$1" "$2" >/dev/null 2>&1; then
    echo "❌ DRIFT: $2 differs from $1"
    DRIFT=1
  fi
}

check "$ROOT/database/schema.sql" "$VENDOR/schema.sql"
for m in 002_processed_messages 003_gmail_checkpoints 004_secret_rotation_log \
         005_pii_access_log 006_customer_identity_resolution 007_customers_pii_encryption; do
  check "$ROOT/database/migrations/${m}.up.sql" "$VENDOR/${m}.up.sql"
done

if [[ "$DRIFT" -eq 0 ]]; then
  echo "✅ staging overlay SQL is in sync with database/"
  echo "   (to refresh after a migration change: re-copy the files into $VENDOR)"
  exit 0
else
  echo ""
  echo "Fix: copy the canonical files into the overlay, e.g.:"
  echo "  cp database/schema.sql deployments/k8s/overlays/staging/sql/schema.sql"
  exit 1
fi
