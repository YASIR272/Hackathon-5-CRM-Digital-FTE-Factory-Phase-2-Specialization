# Scenario 05 — Secret Rotation Under Load

**Window:** T+17:00 · **Gate criteria:** #10 (rotation survives, no outage)

## Hypothesis
Rotating a secret (DB password or an integration token) in AWS Secrets Manager
propagates via ExternalSecret without a service outage: pods pick up the new
value (refresh or rolling restart) and the rotation is audited.

## Blast radius
Whichever service owns the rotated secret. Choose the DB credential for the
broadest test, or an integration token for a narrower one.

## Inject
```bash
NS=crm-staging
# 1. Rotate the value in AWS Secrets Manager (path from values-staging.yaml)
aws secretsmanager rotate-secret --secret-id crm/staging/db   # or put-secret-value

# 2. Let ExternalSecret refresh (or force it)
kubectl -n $NS annotate externalsecret db-credentials force-sync=$(date +%s) --overwrite

# 3. If the app does not hot-reload, trigger a rolling restart
kubectl -n $NS rollout restart deploy/api
```

## Observe
- New secret materializes in the synced K8s Secret (resourceVersion changes).
- Rolling restart keeps availability ≥ 99.5% (no full outage).
- `secret_rotation_log` table records the rotation (Phase 3 migration 004).
- No auth failures after cutover.

## Expected recovery
Zero-downtime if rolling restart is used; new credential active within **≤ 2 min**.

## Kill switch
Roll the secret back to the previous value in Secrets Manager; force-sync again.

## Pass / Fail
- ✅ PASS: no outage, new secret active, rotation audited, no auth errors after.
- ❌ FAIL: outage during rotation, stale-secret auth failures, or no audit row.

**Result:** ☐ PASS ☐ FAIL — availability dip: ____% — observer: ______
