# Scenario 03 — DB Connection Saturation / Failover

**Window:** T+09:00 · **Gate criteria:** #2 (latency), #7 (recovery)

## Hypothesis
Under connection pressure the API degrades gracefully (pool queues, `/readyz`
reflects DB health) and recovers without crash-looping once pressure clears.

## Blast radius
All DB-writing services. Read-only `/livez` should stay green; `/readyz` may go
red during saturation — that is correct behavior, not a failure.

## Inject
```bash
NS=crm-staging
# Option A: saturate the pool with held connections (preferred — reversible)
kubectl -n $NS run pgflood --rm -it --image=postgres:16 --restart=Never -- \
  bash -c 'for i in $(seq 1 50); do psql "$DB_URL" -c "SELECT pg_sleep(60)" & done; wait'

# Option B (managed DB): trigger a failover from the cloud console and time recovery.
```

## Observe
- API p95 latency (Prometheus histogram) — should stay ≤ 300ms or recover to it.
- `/readyz` flips red during saturation, green after — no pod crash-loop.
- No data corruption; in-flight writes either commit or cleanly error+retry.

## Expected recovery
Within **≤ 120s** of pressure clearing, p95 back to ≤ 300ms, `/readyz` green.

## Kill switch
Kill the flood: `kubectl -n $NS delete pod pgflood --force` (or abort failover).

## Pass / Fail
- ✅ PASS: graceful degradation, no crash-loop, p95 recovers ≤ 300ms.
- ❌ FAIL: pod crash-loop, data loss/corruption, or latency stays breached.

**Result:** ☐ PASS ☐ FAIL — p95 peak: ____ms — recovery: ____s — observer: ______
