# Chaos Testing Suite

This directory contains chaos engineering scenarios for validating system resilience, recovery behavior, and graceful degradation under failure conditions.

## Overview

Chaos testing is a critical part of Phase 3 validation. These injectors simulate real-world failure scenarios to verify that the CRM system meets its reliability and resilience requirements (SC-010 through SC-020).

**⚠️ IMPORTANT: All chaos injectors are operator-gated and require explicit `--enable` flag to run.**

## Directory Structure

```
tests/chaos/
├── README.md                    # This file
├── injectors/                   # Individual chaos scenario scripts
│   ├── pod_kill.py             # T071: Random pod termination
│   ├── kafka_partition.py      # T072: Consumer network isolation
│   ├── openai_latency.py       # T073: API latency injection
│   ├── gmail_token_expiry.py   # T074: OAuth token expiry (future)
│   ├── twilio_throttle.py      # T075: Rate limiting simulation (future)
│   └── secret_rotation.py      # T076: Secret rotation testing (future)
├── scenarios/                   # Combined chaos scenarios
│   └── 24h_plan.yaml           # T086: 24-hour gate scenario (future)
└── generator/                   # Synthetic traffic generation
    └── traffic_gen.py          # T077: Multi-channel traffic (future)
```

## Available Chaos Injectors

### T071 — Pod-kill Injector

**Purpose**: Verify zero customer-visible errors during pod failures and validate HPA auto-recovery.

**What it does**:
- Randomly kills one API pod every 5 minutes
- Waits for HPA to replace the pod before next kill
- Monitors for customer-visible errors (5xx responses)
- Validates recovery time and dashboard visibility

**Usage**:
```bash
# Basic usage (30 minutes, kill every 5 minutes)
python tests/chaos/injectors/pod_kill.py --enable

# Custom duration and interval
python tests/chaos/injectors/pod_kill.py --enable --duration 60 --interval 10

# Dry run (no actual pod kills)
DRY_RUN=true python tests/chaos/injectors/pod_kill.py --enable
```

**Environment Variables**:
- `KUBE_NAMESPACE`: Target namespace (default: `crm-staging`)
- `KUBE_CONTEXT`: kubectl context (default: current)
- `TARGET_DEPLOYMENT`: Deployment to target (default: `api`)
- `DRY_RUN`: If `true`, only print actions (default: `false`)
- `GRAFANA_URL`: Grafana dashboard URL for monitoring
- `PROMETHEUS_URL`: Prometheus URL for metrics validation

**Acceptance Criteria**:
- ✅ Runs for 30 minutes with zero customer-visible errors
- ✅ Grafana dashboard shows recovery spikes but no message loss
- ✅ All killed pods are replaced within 60 seconds

**Safety**:
- Requires at least 2 replicas before starting
- Kills only one pod at a time
- Waits for replacement before next kill
- Graceful shutdown via Ctrl+C

---

### T072 — Kafka Partition Injector

**Purpose**: Verify consumer group rebalancing and offset management during network partitions.

**What it does**:
- Isolates one Kafka consumer from the broker for 60 seconds
- Uses iptables DROP rules to simulate network partition
- Monitors consumer lag and rebalancing behavior
- Validates no offset loss or duplicate processing

**Usage**:
```bash
# Basic usage (60 seconds isolation)
python tests/chaos/injectors/kafka_partition.py --enable

# Custom duration
python tests/chaos/injectors/kafka_partition.py --enable --duration 120

# Target specific consumer
python tests/chaos/injectors/kafka_partition.py --enable --target kafka-consumer

# Dry run
DRY_RUN=true python tests/chaos/injectors/kafka_partition.py --enable
```

**Environment Variables**:
- `KUBE_NAMESPACE`: Target namespace (default: `crm-staging`)
- `KUBE_CONTEXT`: kubectl context (default: current)
- `TARGET_DEPLOYMENT`: Consumer deployment (default: `kafka-consumer`)
- `KAFKA_BROKER_SERVICE`: Kafka service name (default: `kafka`)
- `KAFKA_BROKER_PORT`: Kafka port (default: `9092`)
- `DRY_RUN`: If `true`, only print actions (default: `false`)
- `PROMETHEUS_URL`: Prometheus URL for lag monitoring

**Acceptance Criteria**:
- ✅ Consumer rejoins cleanly after isolation ends
- ✅ No offset loss (all messages processed exactly once)
- ✅ No duplicate processing detected
- ✅ Consumer lag returns to zero within 2 minutes of rejoin

**Safety**:
- Uses reversible iptables rules
- Automatic cleanup on exit or error
- Affects only one consumer pod at a time
- Graceful shutdown via Ctrl+C

---

### T073 — OpenAI Latency Injector

**Purpose**: Verify circuit breaker behavior and graceful degradation when OpenAI API is slow.

**What it does**:
- Injects 500ms-2s artificial latency to OpenAI API calls
- Uses tc/netem for realistic network delay simulation
- Monitors circuit breaker state transitions
- Validates DLQ routing and eventual processing

**Usage**:
```bash
# Basic usage (10 minutes, 500-2000ms latency)
python tests/chaos/injectors/openai_latency.py --enable

# Custom duration and latency range
python tests/chaos/injectors/openai_latency.py --enable --duration 15 --min-latency 1000 --max-latency 3000

# Dry run
DRY_RUN=true python tests/chaos/injectors/openai_latency.py --enable
```

**Environment Variables**:
- `KUBE_NAMESPACE`: Target namespace (default: `crm-staging`)
- `KUBE_CONTEXT`: kubectl context (default: current)
- `TARGET_DEPLOYMENT`: Deployment with OpenAI calls (default: `agents`)
- `OPENAI_API_HOST`: OpenAI API hostname (default: `api.openai.com`)
- `DRY_RUN`: If `true`, only print actions (default: `false`)
- `PROMETHEUS_URL`: Prometheus URL for circuit breaker metrics
- `GRAFANA_URL`: Grafana dashboard URL for monitoring

**Acceptance Criteria**:
- ✅ Circuit breaker engages when latency exceeds threshold
- ✅ Responses degrade gracefully (no 5xx errors to customers)
- ✅ DLQ empties after injector stops
- ✅ System returns to normal within 5 minutes of cleanup

**Safety**:
- Uses tc/netem for realistic delay (requires tc in container)
- Automatic cleanup on exit or error
- Affects only one agent pod at a time
- Graceful shutdown via Ctrl+C

---

### T074 — Gmail OAuth Token Expiry Injector

**Purpose**: Verify OAuth refresh token flow and zero message loss during token renewal.

**What it does**:
- Simulates Gmail OAuth token expiry by setting invalid token
- Triggers pod restart to force refresh flow
- Monitors message processing continuity
- Validates secret_rotation_log audit entries

**Usage**:
```bash
# Basic usage
python tests/chaos/injectors/gmail_token_expiry.py --enable

# Dry run
DRY_RUN=true python tests/chaos/injectors/gmail_token_expiry.py --enable
```

**Environment Variables**:
- `KUBE_NAMESPACE`: Target namespace (default: `crm-staging`)
- `KUBE_CONTEXT`: kubectl context (default: current)
- `TARGET_DEPLOYMENT`: Gmail integration deployment (default: `gmail-integration`)
- `GMAIL_SECRET_NAME`: K8s secret name (default: `gmail-oauth-token`)
- `DRY_RUN`: If `true`, only print actions (default: `false`)
- `PROMETHEUS_URL`: Prometheus URL for metrics validation
- `DB_CONNECTION_STRING`: PostgreSQL connection for audit log verification

**Acceptance Criteria**:
- ✅ Refresh token path executes successfully
- ✅ Processing resumes with zero missed messages
- ✅ No customer-visible errors during token renewal
- ✅ Token rotation logged in secret_rotation_log table

**Safety**:
- Backs up current token before expiry simulation
- Automatic token restoration on failure
- Monitors message processing continuity
- Graceful shutdown via Ctrl+C

---

### T075 — Twilio 429 Rate Limit Injector

**Purpose**: Verify retry backoff behavior and DLQ draining during Twilio rate limiting.

**What it does**:
- Simulates Twilio 429 rate limiting by blocking API access
- Uses iptables to block api.twilio.com:443
- Monitors retry backoff and DLQ depth
- Validates DLQ draining after rate limit clears

**Usage**:
```bash
# Basic usage (2 minutes)
python tests/chaos/injectors/twilio_throttle.py --enable

# Custom duration
python tests/chaos/injectors/twilio_throttle.py --enable --duration 5

# Dry run
DRY_RUN=true python tests/chaos/injectors/twilio_throttle.py --enable
```

**Environment Variables**:
- `KUBE_NAMESPACE`: Target namespace (default: `crm-staging`)
- `KUBE_CONTEXT`: kubectl context (default: current)
- `TARGET_DEPLOYMENT`: WhatsApp integration deployment (default: `whatsapp-integration`)
- `TWILIO_API_HOST`: Twilio API hostname (default: `api.twilio.com`)
- `DRY_RUN`: If `true`, only print actions (default: `false`)
- `PROMETHEUS_URL`: Prometheus URL for metrics validation
- `GRAFANA_URL`: Grafana dashboard URL for monitoring

**Acceptance Criteria**:
- ✅ Retries back off exponentially (not thundering herd)
- ✅ DLQ receives messages when retries exhausted
- ✅ DLQ drains to zero after injector stops
- ✅ No customer-visible errors during rate limiting

**Safety**:
- Uses reversible iptables rules
- Automatic cleanup on exit or error
- Affects only one WhatsApp pod at a time
- Graceful shutdown via Ctrl+C

---

### T076 — Secret Rotation Injector

**Purpose**: Verify zero-downtime secret rotation (SIGHUP reload and short-lived token paths).

**What it does**:
- Supports two rotation methods: SIGHUP and token-rotation
- SIGHUP: sends signal for in-place config reload without restart
- Token-rotation: waits for short-lived token refresh cycle
- Monitors auth failures during rotation
- Validates secret_rotation_log audit entries

**Usage**:
```bash
# SIGHUP method (config reload without restart)
python tests/chaos/injectors/secret_rotation.py --enable --method sighup

# Token rotation method (short-lived tokens)
python tests/chaos/injectors/secret_rotation.py --enable --method token-rotation

# Dry run
DRY_RUN=true python tests/chaos/injectors/secret_rotation.py --enable --method sighup
```

**Environment Variables**:
- `KUBE_NAMESPACE`: Target namespace (default: `crm-staging`)
- `KUBE_CONTEXT`: kubectl context (default: current)
- `TARGET_DEPLOYMENT`: Deployment to rotate secrets for (default: `api`)
- `SECRET_NAME`: K8s secret name (default: `api-secrets`)
- `DRY_RUN`: If `true`, only print actions (default: `false`)
- `PROMETHEUS_URL`: Prometheus URL for auth failure monitoring
- `DB_CONNECTION_STRING`: PostgreSQL connection for audit log verification

**Acceptance Criteria**:
- ✅ Rotation produces a secret_rotation_log entry
- ✅ No auth failures in request traces during rotation
- ✅ Services reload config without restart (SIGHUP path)
- ✅ Short-lived tokens rotate cleanly (token-rotation path)

**Safety**:
- Backs up current secret before rotation
- Automatic rollback on failure
- Monitors auth failures during rotation
- Graceful shutdown via Ctrl+C

---

## Prerequisites

### Required Tools
- `kubectl` configured with access to target cluster
- Python 3.9+ with standard library
- `requests` library for Prometheus queries: `pip install requests`

### Required Cluster Setup
- HPA configured on all deployments (T020)
- Prometheus + Grafana observability stack (T024-T026)
- NetworkPolicies allowing chaos injector access (T021)
- At least 2 replicas per deployment for safe testing

### Required Permissions
Chaos injectors need the following Kubernetes permissions:
- `pods/get`, `pods/list` (read pod state)
- `pods/delete` (for pod-kill injector)
- `pods/exec` (for network manipulation)
- `deployments/get` (read replica counts)
- `services/get` (resolve service IPs)

## Safety Guidelines

### Before Running Chaos Tests

1. **Verify staging environment**: Never run against production
2. **Check cluster health**: Ensure all services are healthy
3. **Review monitoring**: Confirm Grafana/Prometheus are accessible
4. **Notify team**: Inform on-call engineers before starting
5. **Read the script**: Understand what each injector does

### During Chaos Tests

1. **Monitor dashboards**: Keep Grafana open during tests
2. **Watch logs**: Tail injector logs for real-time status
3. **Emergency stop**: Use Ctrl+C for graceful shutdown
4. **Document issues**: Note any unexpected behavior

### After Chaos Tests

1. **Verify cleanup**: Check that all injected failures are removed
2. **Review metrics**: Analyze Prometheus/Grafana data
3. **Check DLQ**: Ensure DLQ has drained to zero
4. **Validate recovery**: Confirm system returned to normal state

## Emergency Procedures

### If a chaos injector hangs or fails to clean up:

**Pod-kill injector**:
```bash
# Pods will auto-recover via HPA — no manual cleanup needed
kubectl get pods -n crm-staging -l app=api
```

**Kafka partition injector**:
```bash
# Manually restore iptables if needed
POD_NAME=<isolated-pod-name>
kubectl exec -n crm-staging $POD_NAME -- sh -c "iptables -F OUTPUT"
```

**OpenAI latency injector**:
```bash
# Manually remove tc qdisc if needed
POD_NAME=<affected-pod-name>
kubectl exec -n crm-staging $POD_NAME -- sh -c "tc qdisc del dev eth0 root"
```

### If the cluster becomes unstable:

1. **Stop all chaos injectors**: Ctrl+C on all running scripts
2. **Check pod status**: `kubectl get pods -n crm-staging`
3. **Review recent events**: `kubectl get events -n crm-staging --sort-by='.lastTimestamp'`
4. **Scale up if needed**: `kubectl scale deployment/<name> --replicas=3 -n crm-staging`
5. **Contact on-call**: Escalate if recovery doesn't happen within 5 minutes

## Monitoring During Chaos Tests

### Key Metrics to Watch

**Grafana Dashboards**:
- API latency (p95, p99)
- Error rates (4xx, 5xx)
- Pod restart counts
- Consumer lag
- Circuit breaker state
- DLQ depth

**Prometheus Queries**:
```promql
# Customer-visible errors
sum(rate(http_server_requests_total{status=~"5..",service="api"}[1m]))

# Consumer lag
sum(kafka_consumer_lag{group="crm-ingest-consumer"})

# Circuit breaker state
circuit_breaker_state{service="agents",target="openai"}

# DLQ depth
kafka_topic_partition_current_offset{topic="tickets.dlq"}
```

### Expected Behavior

**During pod-kill**:
- Brief latency spike (< 1s)
- No 5xx errors
- Pod count drops then recovers
- HPA scales up if needed

**During Kafka partition**:
- Consumer lag increases during isolation
- Other consumers pick up load
- Lag returns to zero after rejoin
- No duplicate processing

**During OpenAI latency**:
- Circuit breaker opens
- Requests routed to DLQ
- No customer-facing errors
- DLQ drains after recovery

## Troubleshooting

### Common Issues

**"No pods found for deployment"**:
- Check namespace: `kubectl get pods -n crm-staging`
- Verify deployment name matches TARGET_DEPLOYMENT

**"Failed to resolve Kafka broker IP"**:
- Check service exists: `kubectl get svc kafka -n crm-staging`
- Verify KAFKA_BROKER_SERVICE is correct

**"tc not available in pod"**:
- Container image needs tc/iproute2 installed
- Fallback: injector will log warning and continue with limited functionality

**"PROMETHEUS_URL not set"**:
- Metrics validation will be skipped
- Set PROMETHEUS_URL for full acceptance testing

**"Permission denied" errors**:
- Check RBAC permissions for chaos testing
- Verify ServiceAccount has required roles

## Integration with 24-Hour Gate (M6)

These chaos injectors are building blocks for the 24-hour multi-channel chaos gate (T083-T090). The gate combines:

- Continuous pod-kill (every 5 minutes)
- Periodic Kafka partitions (every 30 minutes)
- OpenAI latency spikes (random intervals)
- Scheduled secret rotation (T+18h)
- Rolling restart (T+12h)

See `scenarios/24h_plan.yaml` (T086) for the full orchestration plan.

## Contributing

When adding new chaos injectors:

1. Follow the existing pattern (argparse, logging, signal handling)
2. Include comprehensive docstring with acceptance criteria
3. Implement dry-run mode for safe testing
4. Add cleanup in `finally` block
5. Document in this README
6. Test in staging before committing

## References

- [Chaos Engineering Principles](https://principlesofchaos.org/)
- [Kubernetes Chaos Mesh](https://chaos-mesh.org/)
- [tc/netem Documentation](https://man7.org/linux/man-pages/man8/tc-netem.8.html)
- Phase 3 Spec: `specs/001-phase3-integration/spec.md`
- Phase 3 Plan: `specs/001-phase3-integration/plan.md`
- ADR 002: Chaos Framework Selection: `history/adr/002-chaos-framework.md`
