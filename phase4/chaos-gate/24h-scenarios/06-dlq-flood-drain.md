# Scenario 06 — DLQ Flood & Drain

**Window:** T+20:00 · **Gate criteria:** #6 (DLQ drains to 0)

## Hypothesis
A burst of poison/unprocessable messages routes cleanly to the DLQ (no infinite
retry, no main-pipeline stall), and the DLQ handler drains them back to 0 after
the cause is cleared — with zero impact on healthy traffic.

## Blast radius
DLQ topic + `dlq-handler` service. Healthy messages continue flowing normally.

## Inject
```bash
NS=crm-staging
# Produce a batch of deliberately malformed messages to the ingest topic
kubectl -n $NS exec deploy/kafka-consumer -- \
  python -m tools.produce_poison --count 100 --topic crm.ingest
# (Use the project's test producer; payloads fail schema validation on purpose.)
```

## Observe
- Poison messages land in `crm.dlq`, NOT retried infinitely on the main topic.
- DLQ depth spikes to ~100 then **drains to 0** as the handler processes them.
- Healthy traffic throughput unaffected during the flood (Grafana).
- DLQ handler metrics (Phase 3 dlq-handler service) show processed count.

## Expected recovery
DLQ depth returns to **0** within **≤ 10 min** of the handler running; no manual
DB surgery required.

## Kill switch
Stop the poison producer; if the handler loops, `kubectl -n $NS scale
deploy/dlq-handler --replicas=0` to pause, inspect, then resume.

## Pass / Fail
- ✅ PASS: poison isolated to DLQ, depth drains to 0, healthy traffic unaffected.
- ❌ FAIL: main pipeline stalls, infinite retry, or DLQ does not drain.

**Result:** ☐ PASS ☐ FAIL — peak DLQ depth: ____ — drain time: ____min — observer: ______
