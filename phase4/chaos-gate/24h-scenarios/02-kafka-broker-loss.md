# Scenario 02 — Kafka Broker Loss

**Window:** T+05:00 · **Gate criteria:** #3 (no message loss)

> ⚠️ **High priority for Phase 4.** Kafka was unreachable in-cluster during the
> last local batch (Phase 3 open finding). This scenario is also the *proof*
> that the staging Kafka path works at all — run a connectivity check first.

## Pre-check (must pass before injecting)
```bash
NS=crm-staging
# Confirm producer→consumer→DB path is live on staging
kubectl -n $NS logs deploy/kafka-consumer --tail=20 | grep -i 'committed\|processed'
```

## Hypothesis
A broker outage pauses consumption but loses **zero** messages: producers
buffer/retry, the consumer resumes from its last committed offset, and every
message eventually lands in `processed_messages`.

## Blast radius
Kafka-dependent flow (ingest → consumer → DB). API reads unaffected.

## Inject
```bash
NS=crm-staging
# Scale the broker down (simulate loss) for ~3 minutes
kubectl -n $NS scale statefulset/kafka --replicas=0
sleep 180
kubectl -n $NS scale statefulset/kafka --replicas=1
```

## Observe
- Consumer lag rises during outage, drains after recovery (Prometheus / Grafana).
- Count produced vs. rows in `processed_messages` before and after — must match.
- No messages silently dropped to DLQ due to the outage.

## Expected recovery
Consumer resumes within **≤ 120s** of broker return; lag returns to ~0.

## Kill switch
`kubectl -n $NS scale statefulset/kafka --replicas=1` (restore immediately).

## Pass / Fail
- ✅ PASS: produced count == processed count (0 loss); lag drains.
- ❌ FAIL: any message lost, or consumer does not resume.

**Result:** ☐ PASS ☐ FAIL — produced/processed: ____/____ — observer: ______
