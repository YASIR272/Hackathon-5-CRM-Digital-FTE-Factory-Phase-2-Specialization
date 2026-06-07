# Scenario 01 — API Pod Kill

**Window:** T+02:00 · **Gate criteria:** #1 (availability), #7 (recovery)

## Hypothesis
Killing one API pod causes no client-visible outage: the remaining replica(s)
serve traffic and Kubernetes reschedules the killed pod within seconds.

## Blast radius
API deployment only (`crm-staging`). DB, Kafka, and other services untouched.

## Inject
```bash
NS=crm-staging
# Kill one API pod (keep the rest)
POD=$(kubectl -n $NS get pods -l app.kubernetes.io/name=api -o name | head -1)
kubectl -n $NS delete "$POD" --grace-period=0 --force
```

## Observe
- `kubectl -n $NS get pods -l app.kubernetes.io/name=api -w` — new pod scheduled.
- Prometheus: API availability stays ≥ 99.5%; no spike in 5xx.
- Continuous load (from `../../testing/load/`) reports no failed requests.

## Expected recovery
New pod `Ready` within **≤ 60s**. Zero failed requests if replicas ≥ 2.

## Kill switch
None needed (single pod). To stop cascading: `kubectl -n $NS scale deploy/api --replicas=2`.

## Pass / Fail
- ✅ PASS: no request failures, replacement pod Ready ≤ 60s.
- ❌ FAIL: any sustained 5xx, or availability dips below 99.5%.

**Result:** ☐ PASS ☐ FAIL — recovery time: ____s — observer: ______
