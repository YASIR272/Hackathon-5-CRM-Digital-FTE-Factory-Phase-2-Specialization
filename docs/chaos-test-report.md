# Phase 3 Chaos Test Report

**Date**: [YYYY-MM-DD]  
**Duration**: 24 hours  
**Environment**: crm-staging  
**Operator**: [Name]  
**Status**: [PASS / FAIL]

---

## Executive Summary

[Brief 2-3 sentence summary of the 24-hour gate outcome]

**Key Results**:
- **Scorecard**: [X/11] success criteria passed
- **Messages Processed**: [total count]
- **Uptime**: [percentage]
- **Incidents**: [count]

---

## Scorecard Results

### How this scorecard is produced (T090)

The final scorecard is **machine-generated**, not hand-filled, so the PASS/FAIL
table below is reproducible from committed evidence:

```bash
# At T+24h, after traffic is stopped:
python tests/chaos/scorecard.py --enable \
  --output docs/artifacts/24h-run-<date>/scorecard.json \
  --markdown docs/artifacts/24h-run-<date>/scorecard.md
```

`tests/chaos/scorecard.py` (T078) computes each criterion **SC-010…SC-020** from
Prometheus queries + database counts + external-API confirmations and emits both
a machine-readable `scorecard.json` and a markdown table. The operator pastes the
generated markdown into the table below and links each row's **Evidence** to the
Grafana panel / Prometheus query / DB result captured in
`docs/artifacts/24h-run-<date>/`.

**Gate rule**: all 11 criteria must be ✅ for a PASS. A run that scores ≤ 10/11 is
a FAIL — it is rolled back and a fresh 24-hour run is scheduled (no mid-flight
patching; Constitution Principle III). Budget for up to two runs.

### Overall Score: [X/11] ✅ PASS | ❌ FAIL

| Criterion | Target | Actual | Status | Evidence |
|-----------|--------|--------|--------|----------|
| **SC-010** | 99.5% availability (p95 < 3s, < 0.5% 5xx) | [actual] | [✅/❌] | [link to Grafana panel] |
| **SC-011** | Zero message loss | [actual loss rate] | [✅/❌] | [Prometheus query result] |
| **SC-012** | Exactly-once processing | [duplicate count] | [✅/❌] | [DB query result] |
| **SC-013** | p95 latency < 3s | [actual p95] | [✅/❌] | [Grafana panel] |
| **SC-014** | p99 latency < 8s (spike) | [actual p99] | [✅/❌] | [Grafana panel] |
| **SC-015** | DLQ drains to zero | [final DLQ depth] | [✅/❌] | [Prometheus query] |
| **SC-016** | Cross-channel identity resolution | [split decisions logged] | [✅/❌] | [DB audit log] |
| **SC-017** | PII encrypted at rest | [pgcrypto enabled] | [✅/❌] | [DB verification] |
| **SC-018** | Secret rotation (zero auth failures) | [auth failure count] | [✅/❌] | [Prometheus query] |
| **SC-019** | Full observability | [traces received] | [✅/❌] | [Tempo/Loki verification] |
| **SC-020** | HPA scales within 2 min | [actual scale time] | [✅/❌] | [K8s events] |

**Automated Scorecard Output**: `docs/artifacts/24h-run-[date]/scorecard.json`

---

## Test Configuration

### Traffic Profile

- **Baseline Rate**: 100 msg/min
- **Spike Rate**: 500 msg/min (every 2 hours)
- **Channel Mix**: 40% webform, 35% gmail, 25% whatsapp
- **Multi-Channel Customers**: 20%
- **Total Messages**: [actual count]

### Chaos Events

| Time | Event | Duration | Impact |
|------|-------|----------|--------|
| T+0h | Continuous pod-kill | 24h | [description] |
| T+0h | Continuous API throttle | 24h | [description] |
| T+12h | Rolling restart | 30 min | [description] |
| T+18h | Secret rotation | 15 min | [description] |
| [add more] | [event] | [duration] | [impact] |

**Chaos Scenario Plan**: `tests/chaos/scenarios/24h_plan.yaml`

---

## Timeline

### Pre-Flight (T-24h to T+0h)

- **T-24h**: Pre-flight checklist executed (`docs/24h-preflight-checklist.md`)
- **T-2h**: Clean staging environment provisioned
- **T-1h**: Traffic generator dry-run (10 minutes)
- **T-30m**: Chaos scenario validation
- **T+0h**: Gate start

### Execution (T+0h to T+24h)

**Hour 0-4** (Shift 1: [Engineer Name])
- [Notable events, interventions, observations]

**Hour 4-8** (Shift 2: [Engineer Name])
- [Notable events, interventions, observations]

**Hour 8-12** (Shift 3: [Engineer Name])
- [Notable events, interventions, observations]

**Hour 12-16** (Shift 4: [Engineer Name])
- [Notable events, interventions, observations]
  - T+12h: Rolling restart executed

**Hour 16-20** (Shift 5: [Engineer Name])
- [Notable events, interventions, observations]
  - T+18h: Secret rotation executed

**Hour 20-24** (Shift 6: [Engineer Name])
- [Notable events, interventions, observations]

### Post-Run (T+24h to T+26h)

- **T+24h**: Traffic generator stopped
- **T+24h**: Final scorecard generated
- **T+24h+30m**: Spot-check of 50 random interactions
- **T+24h+2h**: Artifacts archived

---

## Incidents

### Incident 1: [Title]

- **Time**: T+[X]h
- **Severity**: SEV-[X]
- **Duration**: [X] minutes
- **Root Cause**: [description]
- **Impact**: [customer-facing impact]
- **Mitigation**: [actions taken]
- **Resolution**: [how it was resolved]
- **Lessons Learned**: [key takeaways]

### Incident 2: [Title]

[Repeat structure for each incident]

**Total Incidents**: [count]  
**SEV-1**: [count]  
**SEV-2**: [count]  
**SEV-3**: [count]  
**SEV-4**: [count]

---

## Spot-Check Results

**Sample Size**: 50 random customer interactions  
**Method**: Manual verification of end-to-end flow  
**Checklist**: `docs/24h-spotcheck.md`

### Results

- **Total Checked**: 50
- **Passed**: [count]
- **Failed**: [count]
- **Silent Failures**: [count]

### Failed Interactions

| Correlation ID | Channel | Failure Mode | Root Cause |
|----------------|---------|--------------|------------|
| [id] | [channel] | [description] | [cause] |

**Acceptance**: Zero silent failures (all failures were detected and alerted)

---

## Metrics Summary

### Availability

- **Uptime**: [percentage]
- **p50 Latency**: [value]
- **p95 Latency**: [value]
- **p99 Latency**: [value]
- **Error Rate**: [percentage]

### Throughput

- **Total Messages**: [count]
- **Webform**: [count] ([percentage])
- **Gmail**: [count] ([percentage])
- **WhatsApp**: [count] ([percentage])

### Resilience

- **Pods Killed**: [count]
- **Average Recovery Time**: [seconds]
- **DLQ Peak Depth**: [count]
- **DLQ Final Depth**: [count]
- **Consumer Lag Peak**: [count]
- **Consumer Lag Final**: [count]

### Resource Usage

- **CPU Peak**: [percentage]
- **Memory Peak**: [percentage]
- **HPA Scale Events**: [count]
- **Max Replicas**: [count]

---

## Lessons Learned

### What Worked Well

1. **[Topic]**: [description of what worked and why]
2. **[Topic]**: [description]
3. **[Topic]**: [description]

### What Didn't Work

1. **[Topic]**: [description of what failed and why]
2. **[Topic]**: [description]
3. **[Topic]**: [description]

### Surprises

1. **[Topic]**: [unexpected behavior or outcome]
2. **[Topic]**: [description]

### Action Items

- [ ] **[Action 1]** — Owner: [name] — Due: [date] — Priority: [P0/P1/P2]
- [ ] **[Action 2]** — Owner: [name] — Due: [date] — Priority: [P0/P1/P2]
- [ ] **[Action 3]** — Owner: [name] — Due: [date] — Priority: [P0/P1/P2]

---

## Appendix A: Chaos Events Log

### Pod-Kill Events

| Time | Pod Name | Recovery Time | Impact |
|------|----------|---------------|--------|
| T+[X]m | [pod-name] | [seconds] | [description] |

**Total Pod Kills**: [count]  
**Average Recovery**: [seconds]  
**Max Recovery**: [seconds]

### Kafka Partition Events

| Time | Consumer Pod | Isolation Duration | Lag Impact |
|------|--------------|-------------------|------------|
| T+[X]m | [pod-name] | 60s | [lag increase] |

**Total Partitions**: [count]  
**Average Lag Impact**: [count]

### OpenAI Latency Events

| Time | Latency Injected | Circuit Breaker | DLQ Impact |
|------|------------------|-----------------|------------|
| T+[X]m | [ms range] | [open/closed] | [depth increase] |

**Total Latency Injections**: [count]  
**Circuit Breaker Engagements**: [count]

### Secret Rotation Events

| Time | Secret Name | Method | Auth Failures |
|------|-------------|--------|---------------|
| T+18h | [secret] | SIGHUP | 0 |

**Total Rotations**: [count]  
**Failed Rotations**: [count]

---

## Appendix B: Grafana Snapshots

- **Channel Health Dashboard**: [link to snapshot]
- **Latency Dashboard**: [link to snapshot]
- **Error Rate Dashboard**: [link to snapshot]
- **Resource Usage Dashboard**: [link to snapshot]

---

## Appendix C: Prometheus Queries

### Key Queries Used

```promql
# Availability
sum(rate(http_server_requests_total{status=~"5.."}[5m])) / sum(rate(http_server_requests_total[5m]))

# p95 Latency
histogram_quantile(0.95, rate(http_server_request_duration_seconds_bucket[5m]))

# Message Loss
(sum(increase(messages_submitted_total[24h])) - sum(increase(tickets_created_total[24h]))) / sum(increase(messages_submitted_total[24h]))

# DLQ Depth
sum(kafka_topic_partition_current_offset{topic=~".*\\.dlq"})
```

---

## Appendix D: Database Verification

### Duplicate Check

```sql
SELECT message_id, COUNT(*) as cnt
FROM processed_messages
WHERE processed_at > NOW() - INTERVAL '24 hours'
GROUP BY message_id
HAVING COUNT(*) > 1;
```

**Result**: [count] duplicates

### Identity Resolution Audit

```sql
SELECT decision, COUNT(*) as cnt
FROM customer_identity_decisions
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY decision;
```

**Result**: [breakdown by decision type]

---

## Sign-Off

**Test Lead**: _________________________ Date: _________  
**Security Reviewer**: _________________________ Date: _________  
**Team Lead**: _________________________ Date: _________

**Recommendation**: ⬜ PASS — Promote to production | ⬜ FAIL — Remediate and re-run

---

**Artifacts**: All logs, metrics, and traces archived at `docs/artifacts/24h-run-[date]/`
