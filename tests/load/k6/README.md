# k6 Load Testing Suite

**Purpose**: Operator-gated load tests that verify system performance, scalability, and stability under various traffic patterns.

**Tasks**: T068 (Sustained), T069 (Spike), T070 (Soak)

---

## Test Scripts

### `sustained.js` (T068)
**Scenario**: Steady production traffic — 1000 messages/minute for 30 minutes

**Purpose**:
- Establish baseline performance metrics
- Verify p95 latency < 3s (SC-013 SLO)
- Confirm zero message loss across all channels
- Validate system handles sustained load without degradation

**Channel Mix**: 33% Web Form, 33% Gmail, 34% WhatsApp

**Acceptance**:
- ✅ Zero message loss (all submitted messages result in tickets)
- ✅ p95 response time < 3 seconds
- ✅ Results archived at `tests/load/results/sustained-<date>.json`

### `spike.js` (T069)
**Scenario**: Sudden traffic spike — 0 → 3000 msg/min in 10s, hold 2 min

**Purpose**:
- Test HPA autoscaling responsiveness
- Validate burst handling without crashes
- Confirm p99 latency < 8s during spike
- Test queue backpressure and recovery

**Channel Mix**: 33% Web Form, 33% Gmail, 34% WhatsApp

**Acceptance**:
- ✅ HPA scales within 2 minutes (verify via kubectl or Grafana)
- ✅ p99 response time < 8 seconds during spike
- ✅ No pod crashes or OOM kills

### `soak.js` (T070)
**Scenario**: Long-running stability — 500 msg/min for 4 hours

**Purpose**:
- Detect memory leaks (RSS stable after warmup)
- Validate extended load handling without degradation
- Confirm DLQ drains to zero (no backlog accumulation)
- Test connection pool stability and resource cleanup

**Channel Mix**: 33% Web Form, 33% Gmail, 34% WhatsApp

**Acceptance**:
- ✅ RSS/memory stable post-warmup (no continuous growth)
- ✅ Zero message loss over 4 hours
- ✅ DLQ drains to zero

---

## Prerequisites

### Software
```bash
# Install k6 (https://k6.io/docs/getting-started/installation/)
# macOS
brew install k6

# Windows
choco install k6

# Linux
sudo gpg -k
sudo gpg --no-default-keyring --keyring /usr/share/keyrings/k6-archive-keyring.gpg --keyserver hkp://keyserver.ubuntu.com:80 --recv-keys C5AD17C747E3415A3642D57D77C6C491D6AC1D69
echo "deb [signed-by=/usr/share/keyrings/k6-archive-keyring.gpg] https://dl.k6.io/deb stable main" | sudo tee /etc/apt/sources.list.d/k6.list
sudo apt-get update
sudo apt-get install k6
```

### Cluster Requirements
- Live staging cluster with all three channels deployed
- HPA configured (T020) with metrics-server installed
- Full observability stack (Prometheus, Grafana, Loki, Tempo)
- Kafka cluster with sufficient capacity (3 brokers minimum)
- PostgreSQL with connection pooling configured

### Access Requirements
- `kubectl` access to staging namespace (`crm-staging`)
- API bearer token for internal endpoints (`STAGING_API_TOKEN`)
- Grafana access for real-time monitoring
- Kafka admin access for consumer group inspection

---

## Environment Variables

### Common (All Tests)
```bash
export BASE_URL="https://staging.crm.example.com"
export API_TOKEN="<bearer-token>"
export WEB_FORM_RATIO="0.33"
export GMAIL_RATIO="0.33"
export WHATSAPP_RATIO="0.34"
```

### T068 — Sustained Load
```bash
export DURATION="30m"           # Test duration
export TARGET_RATE="1000"       # Messages per minute
```

### T069 — Spike Load
```bash
export SPIKE_RATE="3000"        # Peak messages per minute
export RAMP_UP_DURATION="10s"   # Time to reach peak
export HOLD_DURATION="2m"       # Time at peak
export RAMP_DOWN_DURATION="10s" # Time to return to zero
```

### T070 — Soak Load
```bash
export DURATION="4h"            # Test duration
export TARGET_RATE="500"        # Messages per minute
export WARMUP_DURATION="10m"    # Warmup before metrics collection
```

---

## Running the Tests

### T068 — Sustained Load (30 minutes)
```bash
# Create results directory
mkdir -p tests/load/results

# Run test with JSON output
k6 run --out json=tests/load/results/sustained-$(date +%Y%m%d-%H%M%S).json \
       tests/load/k6/sustained.js

# Inspect results
k6 inspect tests/load/results/sustained-<timestamp>.json
```

### T069 — Spike Load (2-3 minutes)
```bash
# Monitor HPA in separate terminal BEFORE starting test
kubectl get hpa -n crm-staging -w

# Monitor pod count in another terminal
kubectl get pods -n crm-staging -l app=api -w

# Run spike test
k6 run --out json=tests/load/results/spike-$(date +%Y%m%d-%H%M%S).json \
       tests/load/k6/spike.js

# Verify HPA scaled
kubectl describe hpa -n crm-staging
```

### T070 — Soak Load (4 hours)
```bash
# Monitor memory in separate terminal
watch -n 60 'kubectl top pods -n crm-staging --containers'

# Monitor DLQ depth in Grafana
# Dashboard: Phase 3 Channel Health → Panel 8 (DLQ Depth)

# Run soak test (long-running, consider tmux/screen)
k6 run --out json=tests/load/results/soak-$(date +%Y%m%d-%H%M%S).json \
       tests/load/k6/soak.js

# Post-test verification
kubectl top pods -n crm-staging
kubectl exec -n crm-staging kafka-0 -- kafka-consumer-groups.sh \
  --bootstrap-server localhost:9092 --describe --group ingest-consumer
```

---

## Monitoring During Tests

### Real-Time Metrics (Grafana)
- **Dashboard**: Phase 3 Channel Health
- **Key Panels**:
  - Panel 1-4: Channel message rates (inbound/outbound)
  - Panel 5-7: Latency percentiles (p50/p95/p99)
  - Panel 8: DLQ depth (should stay at 0)
  - Panel 9-10: Error rates by channel

### HPA Scaling (kubectl)
```bash
# Watch HPA events
kubectl get hpa -n crm-staging -w

# Describe HPA for scaling history
kubectl describe hpa api-hpa -n crm-staging

# Check current pod count
kubectl get pods -n crm-staging -l app=api
```

### Memory Usage (kubectl)
```bash
# Current memory usage
kubectl top pods -n crm-staging --containers

# Memory over time (watch mode)
watch -n 30 'kubectl top pods -n crm-staging --containers'

# Check for OOM kills
kubectl get pods -n crm-staging -o json | jq '.items[] | select(.status.containerStatuses[]?.lastState.terminated.reason == "OOMKilled")'
```

### Consumer Lag (Kafka)
```bash
# Check consumer group lag
kubectl exec -n crm-staging kafka-0 -- kafka-consumer-groups.sh \
  --bootstrap-server localhost:9092 \
  --describe \
  --group ingest-consumer

# Expected output: LAG column should be < 100 during steady state
```

### DLQ Depth (Kafka)
```bash
# Check DLQ topic message count
kubectl exec -n crm-staging kafka-0 -- kafka-run-class.sh kafka.tools.GetOffsetShell \
  --broker-list localhost:9092 \
  --topic inbound.webform.dlq \
  --time -1

# Expected: 0 messages in DLQ
```

---

## Interpreting Results

### k6 Output Metrics

**http_req_duration**: Response time distribution
- `p(95)`: 95th percentile latency (T068/T070 threshold: < 3s)
- `p(99)`: 99th percentile latency (T069 threshold: < 8s)
- `avg`: Average response time
- `max`: Maximum response time observed

**http_req_failed**: Error rate
- `rate`: Percentage of failed requests
- T068/T070 threshold: < 1%
- T069 threshold: < 5% (spike allows higher error rate)

**Custom Metrics**:
- `message_loss_rate`: Percentage of messages that didn't result in tickets
- `messages_submitted`: Total messages sent
- `tickets_created`: Total tickets created (should equal messages_submitted)
- `pod_crashes`: Count of 503/connection-refused errors (T069 only)

### Success Criteria

**T068 — Sustained Load**:
- ✅ `http_req_duration p(95) < 3000ms`
- ✅ `http_req_failed rate < 0.01` (< 1%)
- ✅ `message_loss_rate < 0.001` (< 0.1%)
- ✅ Results file exists at `tests/load/results/sustained-<date>.json`

**T069 — Spike Load**:
- ✅ `http_req_duration p(99) < 8000ms`
- ✅ `pod_crashes count < 1`
- ✅ HPA scaled from 1 → N pods within 2 minutes (verify via kubectl)
- ✅ All pods returned to healthy state after ramp-down

**T070 — Soak Load**:
- ✅ `http_req_duration p(95) < 3000ms` (same as sustained)
- ✅ `message_loss_rate < 0.001`
- ✅ Memory growth < 10% per hour (verify via kubectl top)
- ✅ DLQ depth = 0 at test end (verify via Kafka or Grafana)

---

## Troubleshooting

### High Latency (p95 > 3s or p99 > 8s)

**Symptoms**: k6 reports high percentile latencies

**Checks**:
1. Database connection pool exhausted: `kubectl logs -n crm-staging -l app=api | grep "connection pool"`
2. Kafka producer backpressure: `kubectl logs -n crm-staging -l app=api | grep "kafka"`
3. CPU throttling: `kubectl top pods -n crm-staging` (check if at limits)
4. Network latency: `kubectl exec -n crm-staging api-<pod> -- ping postgres.crm-staging.svc`

**Mitigations**:
- Increase HPA max replicas (T020 manifests)
- Increase resource limits (T016 base manifests)
- Tune database connection pool size
- Check for slow queries: `SELECT * FROM pg_stat_activity WHERE state = 'active' AND query_start < now() - interval '5 seconds';`

### Message Loss (message_loss_rate > 0.1%)

**Symptoms**: `tickets_created` < `messages_submitted`

**Checks**:
1. DLQ depth climbing: Grafana panel 8 or `kafka-topics.sh --describe`
2. Consumer lag growing: `kafka-consumer-groups.sh --describe`
3. Database write failures: `kubectl logs -n crm-staging -l app=kafka-consumer | grep ERROR`
4. Dedup false positives: Check `processed_messages` table for duplicates

**Mitigations**:
- Drain DLQ: `python -m services.dlq_handler.cli replay --max 1000`
- Scale consumer replicas: `kubectl scale deploy kafka-consumer --replicas=3`
- Check database health: `kubectl exec -n crm-staging postgres-0 -- pg_isready`

### HPA Not Scaling (T069 specific)

**Symptoms**: Pod count stays at 1 during spike

**Checks**:
1. Metrics-server installed: `kubectl get apiservice v1beta1.metrics.k8s.io`
2. HPA can read metrics: `kubectl get hpa -n crm-staging -o yaml | grep currentMetrics`
3. CPU utilization above threshold: `kubectl top pods -n crm-staging`
4. HPA events: `kubectl describe hpa api-hpa -n crm-staging | grep Events`

**Mitigations**:
- Install metrics-server: `kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml`
- Lower HPA target utilization: Edit `deployments/k8s/hpa/hpa-api.yaml` (currently 70%)
- Verify resource requests are set: `kubectl get deploy api -n crm-staging -o yaml | grep resources`

### Memory Growth (T070 specific)

**Symptoms**: RSS increases continuously over 4 hours

**Checks**:
1. Heap dump: `kubectl exec -n crm-staging api-<pod> -- python -m memory_profiler`
2. Connection leaks: `kubectl exec -n crm-staging postgres-0 -- psql -c "SELECT count(*) FROM pg_stat_activity;"`
3. Kafka producer not closing: `kubectl logs -n crm-staging -l app=api | grep "producer close"`
4. OTel span accumulation: Check if spans are being exported

**Mitigations**:
- Restart pods to confirm leak (memory should drop): `kubectl rollout restart deploy/api -n crm-staging`
- Review connection pool configuration in `services/api/main.py`
- Check for circular references in Python code
- Profile with `py-spy`: `kubectl exec -n crm-staging api-<pod> -- py-spy top --pid 1`

### DLQ Accumulation (T070 specific)

**Symptoms**: DLQ depth > 0 and growing

**Checks**:
1. Peek DLQ messages: `python -m services.dlq_handler.cli peek --topic inbound.webform.dlq --limit 10`
2. Check error headers: Messages in DLQ have `error` header explaining failure
3. Structural vs transient: Repeated same error = structural, varied errors = transient

**Mitigations**:
- Transient errors: Wait for DLQ handler auto-replay (T039)
- Structural errors: Fix root cause, then replay: `python -m services.dlq_handler.cli replay`
- Schema mismatch: Check OpenAPI contracts (T035, T050, T060)

---

## CI Integration

These tests are **operator-gated** and do NOT run automatically in CI. They must be invoked explicitly by the on-call operator after:
1. Staging cluster is provisioned and healthy
2. All channels are deployed and verified (T043, T054, T064)
3. Observability stack is operational (T022-T026)
4. HPA and metrics-server are configured (T020)

The tests are designed for manual execution with real-time monitoring. Automated CI runs would require:
- Dedicated load-testing cluster (separate from staging)
- Automated result validation scripts
- Integration with Grafana API for metric collection
- Slack/PagerDuty integration for failure alerts

---

## Related Artifacts

- **Spec**: `specs/001-phase3-integration/spec.md` (SC-013 SLO, FR-028 load requirements)
- **Plan**: `specs/001-phase3-integration/plan.md` (M5 — Load Testing milestone)
- **Tasks**: `specs/001-phase3-integration/tasks.md` (T068-T070)
- **HPA Manifests**: `deployments/k8s/hpa/` (T020)
- **Base Deployments**: `deployments/k8s/base/` (T016 — resource requests/limits)
- **Grafana Dashboards**: `observability/grafana/dashboards/` (T023, T042, T053, T062)
- **DLQ Handler**: `services/dlq-handler/` (T039)
- **Runbook**: `docs/runbook.md` (T044, T055, T063)
