# Phase 3 On-Call Playbook

**Purpose**: Quick-reference guide for on-call engineers responding to Phase 3 incidents. Covers escalation paths, emergency procedures, rollback commands, and paging rules.

**Target Audience**: On-call engineers (L1/L2), incident commanders

**Last Updated**: 2026-05-06

---

## Table of Contents

- [On-Call Rotation](#on-call-rotation)
- [Incident Response Process](#incident-response-process)
- [Escalation Paths](#escalation-paths)
- [Emergency Procedures](#emergency-procedures)
- [Rollback Procedures](#rollback-procedures)
- [Secret Rotation](#secret-rotation)
- [Paging Rules](#paging-rules)
- [Common Incidents](#common-incidents)
- [Trace Lookup Procedure](#trace-lookup-procedure-t067)
- [Post-Incident](#post-incident)

---

## On-Call Rotation

### Schedule

- **Rotation**: 7-day shifts, Monday 9am to Monday 9am (local time)
- **Handoff**: Monday 9am via Slack #on-call-handoff channel
- **Coverage**: 24/7 with primary and secondary on-call

### Responsibilities

**Primary On-Call**:
- Respond to PagerDuty alerts within 5 minutes
- Triage and resolve incidents using runbook procedures
- Escalate to secondary if unable to resolve within 30 minutes
- Document all incidents in incident tracker

**Secondary On-Call**:
- Backup for primary (respond if primary doesn't ack within 10 minutes)
- Available for escalations from primary
- Cover planned absences for primary

### Handoff Checklist

At the start of your shift:
- [ ] Verify PagerDuty schedule shows you as primary
- [ ] Review open incidents from previous shift
- [ ] Check Grafana dashboards for baseline health
- [ ] Review recent deployments (last 48 hours)
- [ ] Test access to staging cluster: `kubectl get pods -n crm-staging`
- [ ] Verify access to Grafana, Prometheus, Loki, Tempo
- [ ] Review any ongoing maintenance windows

---

## Incident Response Process

### Step 1: Acknowledge (< 5 minutes)

1. **Ack the page** in PagerDuty
2. **Check the alert** — read the alert description and runbook link
3. **Assess severity** using the severity matrix below

### Step 2: Triage (< 10 minutes)

1. **Open Grafana** — navigate to `phase3-channel-health` dashboard
2. **Check key metrics**:
   - Error rate (should be < 0.5%)
   - Latency (p95 should be < 3s)
   - DLQ depth (should be 0)
   - Consumer lag (should be < 50)
3. **Identify affected channel** — webform, gmail, or whatsapp
4. **Check recent changes** — deployments, config changes, secret rotations

### Step 3: Mitigate (< 30 minutes)

1. **Follow the runbook** — `docs/runbook.md` has per-channel procedures
2. **Document actions** — log all commands in incident tracker
3. **Communicate** — post status updates in #incidents channel every 15 minutes
4. **Escalate if needed** — see escalation paths below

### Step 4: Resolve

1. **Verify fix** — confirm metrics return to baseline
2. **Monitor for 15 minutes** — ensure issue doesn't recur
3. **Close the incident** in PagerDuty
4. **Post mortem** — schedule if severity ≥ SEV-2

### Severity Matrix

| Severity | Definition | Response Time | Escalation |
|----------|------------|---------------|------------|
| **SEV-1** | Complete outage, all channels down | Immediate | Page secondary + architect |
| **SEV-2** | Partial outage, one channel down or degraded | < 5 min | Page secondary if not resolved in 30 min |
| **SEV-3** | Degraded performance, SLO breach | < 15 min | Escalate to L2 if not resolved in 1 hour |
| **SEV-4** | Minor issue, no customer impact | < 1 hour | No escalation required |

---

## Escalation Paths

### L1 → L2 (Secondary On-Call)

**When to escalate**:
- Unable to resolve within 30 minutes
- Runbook procedures don't resolve the issue
- Multiple channels affected simultaneously
- Severity escalates from SEV-3 to SEV-2

**How to escalate**:
1. Page secondary via PagerDuty: "Escalate to L2"
2. Post in #incidents: "@secondary-oncall escalating [incident-id]"
3. Provide context: what you've tried, current state, suspected root cause

### L2 → Architect

**When to escalate**:
- Structural failures (schema drift, contract violations)
- Security incidents (potential breach, PII leak)
- Database corruption or data loss
- Severity escalates to SEV-1

**How to escalate**:
1. Page architect via PagerDuty: "Escalate to Architect"
2. Post in #incidents: "@architect escalating [incident-id]"
3. Provide: timeline, impact, attempted mitigations, suspected root cause

### Emergency Escalation (SEV-1)

**Immediate actions**:
1. Page **both** secondary and architect simultaneously
2. Post in #incidents: "SEV-1: [brief description]"
3. Start incident bridge: Zoom link in #incidents channel description
4. Assign incident commander (usually secondary on-call)

---

## Emergency Procedures

### Complete Outage (All Channels Down)

**Symptoms**: All channels returning 5xx, Grafana shows 100% error rate

**Immediate Actions**:
1. **Check cluster health**:
   ```bash
   kubectl get nodes
   kubectl get pods -n crm-staging
   ```

2. **Check ingress**:
   ```bash
   kubectl get ingress -n crm-staging
   curl -I https://crm-staging.example.com/healthz
   ```

3. **Check database**:
   ```bash
   kubectl exec -it deploy/postgres-0 -n crm-staging -- psql -U postgres -c "SELECT 1"
   ```

4. **Check Kafka**:
   ```bash
   kubectl get pods -n crm-staging -l app=kafka
   ```

5. **If infrastructure is healthy**, check recent deployments:
   ```bash
   kubectl rollout history deploy/api -n crm-staging
   ```

6. **Rollback if recent deployment** (see Rollback Procedures below)

### Database Emergency

**Symptoms**: Connection errors, query timeouts, data corruption

**Immediate Actions**:
1. **Check database pod**:
   ```bash
   kubectl get pods -n crm-staging -l app=postgres
   kubectl logs -n crm-staging -l app=postgres --tail=100
   ```

2. **Check connections**:
   ```bash
   kubectl exec -it deploy/postgres-0 -n crm-staging -- \
     psql -U postgres -c "SELECT count(*) FROM pg_stat_activity;"
   ```

3. **If connection pool exhausted**, restart consuming services:
   ```bash
   kubectl rollout restart deploy/api -n crm-staging
   kubectl rollout restart deploy/kafka-consumer -n crm-staging
   ```

4. **If database is corrupted**, escalate to DBA immediately

### Kafka Emergency

**Symptoms**: Consumer lag climbing, broker pods crashing, topic unavailable

**Immediate Actions**:
1. **Check broker health**:
   ```bash
   kubectl get pods -n crm-staging -l app=kafka
   kubectl logs -n crm-staging kafka-0 --tail=100
   ```

2. **Check topic health**:
   ```bash
   kubectl exec -it deploy/kafka-cli -n crm-staging -- \
     kafka-topics.sh --bootstrap-server kafka:9092 --describe
   ```

3. **If broker is down**, restart:
   ```bash
   kubectl delete pod kafka-0 -n crm-staging
   ```

4. **If topic has no leader**, trigger leader election:
   ```bash
   kubectl exec -it deploy/kafka-cli -n crm-staging -- \
     kafka-leader-election.sh --bootstrap-server kafka:9092 \
     --election-type PREFERRED --all-topic-partitions
   ```

### Security Incident

**Symptoms**: Unusual access patterns, PII leak, unauthorized access

**Immediate Actions**:
1. **Isolate affected service**:
   ```bash
   kubectl scale deploy/<service> --replicas=0 -n crm-staging
   ```

2. **Capture evidence**:
   ```bash
   kubectl logs -n crm-staging <pod-name> > incident-logs-$(date +%Y%m%d-%H%M%S).log
   ```

3. **Page security team** via PagerDuty: "Security Incident"

4. **Do NOT**:
   - Delete logs or pods
   - Modify database records
   - Communicate publicly about the incident

5. **Follow security incident response plan** (separate document)

---

## Rollback Procedures

### Application Rollback

**When to rollback**:
- New deployment causes error rate > 5%
- New deployment causes p95 latency > 5s
- New deployment causes complete outage
- Within 2 hours of deployment

**How to rollback**:

1. **Identify the deployment**:
   ```bash
   kubectl rollout history deploy/<service> -n crm-staging
   ```

2. **Rollback to previous version**:
   ```bash
   kubectl rollout undo deploy/<service> -n crm-staging
   ```

3. **Verify rollback**:
   ```bash
   kubectl rollout status deploy/<service> -n crm-staging
   ```

4. **Monitor metrics** for 15 minutes to confirm stability

5. **Document rollback** in incident tracker with reason

**Services that can be rolled back safely**:
- `api` (FastAPI backend)
- `kafka-consumer` (ingest, response consumers)
- `gmail-integration`
- `whatsapp-integration`
- `dlq-handler`
- `web-form` (Next.js frontend)

**Services that require caution**:
- `postgres` (database migrations may not be reversible)
- `kafka` (broker version changes require careful planning)

### Database Migration Rollback

**When to rollback**:
- Migration causes data corruption
- Migration causes query performance degradation
- Migration breaks application compatibility

**How to rollback**:

1. **Check migration status**:
   ```bash
   kubectl exec -it deploy/postgres-0 -n crm-staging -- \
     psql -U postgres -d crm -c "SELECT * FROM schema_migrations ORDER BY version DESC LIMIT 5;"
   ```

2. **Run down migration** (if available):
   ```bash
   kubectl exec -it deploy/postgres-0 -n crm-staging -- \
     psql -U postgres -d crm -f /migrations/<version>.down.sql
   ```

3. **Verify rollback**:
   ```bash
   kubectl exec -it deploy/postgres-0 -n crm-staging -- \
     psql -U postgres -d crm -c "\d <table_name>"
   ```

4. **Escalate to DBA** if down migration is not available

### Configuration Rollback

**When to rollback**:
- ConfigMap change causes service crash
- Secret rotation causes auth failures

**How to rollback**:

1. **Identify the ConfigMap/Secret**:
   ```bash
   kubectl get configmap -n crm-staging
   kubectl describe configmap <name> -n crm-staging
   ```

2. **Restore from backup** (if available):
   ```bash
   kubectl apply -f backups/configmap-<name>-<date>.yaml
   ```

3. **Trigger reload**:
   ```bash
   kubectl rollout restart deploy/<service> -n crm-staging
   ```

4. **If no backup**, manually edit:
   ```bash
   kubectl edit configmap <name> -n crm-staging
   ```

---

## Secret Rotation

### Planned Secret Rotation

**Frequency**: Quarterly (every 90 days)

**Procedure**:

1. **Pre-rotation checklist**:
   - [ ] Schedule maintenance window (low-traffic period)
   - [ ] Notify team in #announcements 24 hours in advance
   - [ ] Verify backup secrets are available
   - [ ] Test rotation in staging first

2. **Rotation steps**:

   a. **Update secret in external store** (AWS Secrets Manager):
      ```bash
      aws secretsmanager update-secret \
        --secret-id crm-phase3/<service>/<secret-name> \
        --secret-string '<new-value>'
      ```

   b. **Force ExternalSecret reconciliation**:
      ```bash
      kubectl annotate externalsecret <name> -n crm-staging \
        force-sync=$(date +%s) --overwrite
      ```

   c. **Trigger SIGHUP reload** (for services that support it):
      ```bash
      kubectl exec deploy/<service> -n crm-staging -- kill -HUP 1
      ```

   d. **Or restart deployment** (for services that don't support SIGHUP):
      ```bash
      kubectl rollout restart deploy/<service> -n crm-staging
      ```

3. **Verify rotation**:
   ```bash
   kubectl logs -n crm-staging -l app=<service> --tail=20 | \
     grep "token_rotated"
   ```

4. **Check for auth failures**:
   ```bash
   kubectl logs -n crm-staging -l app=<service> --tail=100 | \
     grep "401\|403\|unauthorized"
   ```

5. **Update rotation log**:
   ```sql
   INSERT INTO secret_rotation_log (secret_name, rotated_at, rotated_by)
   VALUES ('<secret-name>', NOW(), '<your-name>');
   ```

### Emergency Secret Rotation

**When to rotate immediately**:
- Secret leaked in logs or public repository
- Suspected compromise or unauthorized access
- External service reports credential abuse

**Procedure**:

1. **Revoke old secret immediately** in external service (Twilio, Google, etc.)

2. **Generate new secret** in external service

3. **Update in AWS Secrets Manager**:
   ```bash
   aws secretsmanager update-secret \
     --secret-id crm-phase3/<service>/<secret-name> \
     --secret-string '<new-value>'
   ```

4. **Force immediate reconciliation**:
   ```bash
   kubectl annotate externalsecret <name> -n crm-staging \
     force-sync=$(date +%s) --overwrite
   kubectl rollout restart deploy/<service> -n crm-staging
   ```

5. **Monitor for auth failures** for 15 minutes

6. **Document incident** in security incident tracker

---

## Paging Rules

### Alert Routing

| Alert | Severity | Page | Escalation |
|-------|----------|------|------------|
| `HighErrorRate` (> 5%) | SEV-2 | Primary | Secondary after 30 min |
| `HighLatency` (p95 > 5s) | SEV-3 | Primary | L2 after 1 hour |
| `DLQDepthHigh` (> 100) | SEV-3 | Primary | L2 after 1 hour |
| `ConsumerLagHigh` (> 500) | SEV-3 | Primary | L2 after 1 hour |
| `DatabaseDown` | SEV-1 | Primary + Secondary | Architect immediately |
| `KafkaDown` | SEV-1 | Primary + Secondary | Architect immediately |
| `SecurityViolation` (spike) | SEV-2 | Primary + Security | Security team immediately |
| `PodCrashLoop` | SEV-3 | Primary | L2 after 30 min |
| `DiskSpaceHigh` (> 85%) | SEV-3 | Primary | Platform team after 1 hour |

### Alert Suppression

**Maintenance Windows**:
- Suppress alerts during planned maintenance
- Document suppression in #announcements
- Re-enable alerts immediately after maintenance

**How to suppress**:
```bash
# Silence alert in Prometheus Alertmanager
curl -X POST http://alertmanager:9093/api/v1/silences \
  -d '{
    "matchers": [{"name": "alertname", "value": "<alert-name>"}],
    "startsAt": "<start-time>",
    "endsAt": "<end-time>",
    "createdBy": "<your-name>",
    "comment": "Planned maintenance"
  }'
```

---

## Common Incidents

### Incident: High Error Rate

**Runbook**: `docs/runbook.md` → per-channel section

**Quick Checks**:
1. Recent deployment? → Rollback
2. Database connection errors? → Restart consuming services
3. External API down? → Check circuit breaker state
4. DLQ depth climbing? → Investigate failed messages

### Incident: High Latency

**Runbook**: `docs/runbook.md` → Performance Degradation

**Quick Checks**:
1. Database slow queries? → Check `pg_stat_statements`
2. CPU/memory constrained? → Check HPA scaling
3. Consumer lag? → Scale up consumers
4. External API slow? → Check circuit breaker

### Incident: DLQ Depth Climbing

**Runbook**: `docs/runbook.md` → DLQ Handler

**Quick Checks**:
1. Peek at messages: `kubectl exec deploy/dlq-handler -- python -m services.dlq_handler.cli peek --topic <topic> --limit 5`
2. Transient failures? → Replay after root cause fixed
3. Structural failures? → Open incident, do NOT replay

### Incident: Consumer Lag

**Runbook**: `docs/runbook.md` → Performance Degradation

**Quick Checks**:
1. Scale up consumers: `kubectl scale deploy/kafka-consumer --replicas=5`
2. Check for processing errors in logs
3. Verify Kafka broker health

---

## Trace Lookup Procedure (T067)

**Goal**: given any `correlation_id`, follow one customer interaction end-to-end
— **ingress → Kafka → consumer → agent → DB → outbound** — in under **2 minutes**.
This is the single most-used debugging move during the gate and for any
"where did this message go?" incident (User Story 6, Constitution Principle IV).

Every request carries one `correlation_id` from the edge; every log line, span,
and ticket row is stamped with it.

### Fast path — scripted (recommended)

The trace-lookup is automated and is the same probe the E2E test uses:

```bash
# Seed + verify a known correlation_id across Tempo + Loki + Prometheus
python tests/e2e/cross_channel/trace_lookup.spec.py
# or, for an id already in flight, the obs smoke runner:
OBS_SMOKE_CID=<correlation_id> OBS_SMOKE_LIVE=1 python tests/e2e/obs_smoke/smoke.py
```

A PASS prints, per signal, where it was found plus drill-in URLs for Tempo, Loki,
and Prometheus you can paste straight into a browser. A FAIL tells you **which
hop is missing** — that hop is your incident.

### Manual path — three backends, one id

If the scripted path is unavailable, query each backend directly. Open the
`phase3-channel-health` Grafana dashboard first; it links all three.

**1. Tempo (the span tree — does the whole path exist?)**

```
TraceQL:  { .correlation_id = "<correlation_id>" }
```

Expect a single trace whose spans walk ingress → Kafka produce → consumer →
agent tool calls → DB write → outbound send. A **missing span** localizes the
failure to that service. ≥ 3 spans = cross-service propagation is intact.

**2. Loki (the log line — what did each hop say?)**

```
LogQL:  {correlation_id="<correlation_id>"}
```

Reads the structured JSON logs (PII already redacted, T012) for every service
that touched the request. Use this to read the actual error text at the failing
hop Tempo pointed you to.

**3. Prometheus (did it move the metrics?)**

```promql
# freshness / rate for the service that should have handled it
http_server_requests_total{service="api"}
```

Prometheus is aggregate, not per-id — use it to confirm the hop was *live* (recent
samples) rather than to find the specific request.

**4. Database (did it land?)**

```bash
curl -s "$API/api/internal/tickets/by-correlation/<correlation_id>" | jq .
```

Confirms the interaction produced exactly one ticket with the right channel
attribution.

### Interpreting the result

| Symptom | Likely hop | Next step |
|---------|-----------|-----------|
| No trace in Tempo at all | ingress / OTel not wired | check the edge service is up + instrumented |
| Trace stops before Kafka | producer failure | `docs/runbook.md` → source channel section |
| Trace stops at consumer | ingest/response consumer error | check consumer logs in Loki + DLQ depth |
| Trace reaches DB but no outbound | response/outbound path | `docs/runbook.md` → channel outbound section |
| Ticket missing but trace complete | dedup mis-fire | inspect `processed_messages` for the `message_id` |

**Acceptance (T067)**: a seeded `correlation_id` is traceable across all hops in
Tempo + Grafana within 2 minutes using this procedure. The scripted spec
(`tests/e2e/cross_channel/trace_lookup.spec.py`) is the automated proof; this
section is the human procedure it backs.

---

## Post-Incident

### Immediate (< 1 hour after resolution)

1. **Close PagerDuty incident** with resolution summary
2. **Post in #incidents**: "RESOLVED: [incident-id] - [brief summary]"
3. **Update incident tracker** with timeline and actions taken
4. **Thank responders** in #incidents channel

### Follow-Up (< 24 hours)

1. **Schedule post-mortem** (if SEV-2 or higher)
2. **Create action items** for preventive measures
3. **Update runbook** if new procedures were discovered
4. **Update alerts** if false positive or missed detection

### Post-Mortem Template

```markdown
# Post-Mortem: [Incident Title]

**Date**: YYYY-MM-DD
**Duration**: X hours
**Severity**: SEV-X
**Responders**: [names]

## Summary
[Brief description of what happened]

## Timeline
- HH:MM - Alert fired
- HH:MM - On-call acknowledged
- HH:MM - Root cause identified
- HH:MM - Mitigation applied
- HH:MM - Incident resolved

## Root Cause
[Detailed explanation]

## Impact
- Affected channels: [list]
- Customer impact: [description]
- Messages lost: [count]
- Downtime: [duration]

## What Went Well
- [list]

## What Went Wrong
- [list]

## Action Items
- [ ] [Action 1] - Owner: [name] - Due: [date]
- [ ] [Action 2] - Owner: [name] - Due: [date]

## Lessons Learned
[Key takeaways]
```

---

## Quick Reference

### Essential Commands

```bash
# Check cluster health
kubectl get nodes
kubectl get pods -n crm-staging

# Check service logs
kubectl logs -n crm-staging -l app=<service> --tail=100

# Restart service
kubectl rollout restart deploy/<service> -n crm-staging

# Rollback deployment
kubectl rollout undo deploy/<service> -n crm-staging

# Scale service
kubectl scale deploy/<service> --replicas=<count> -n crm-staging

# Check consumer lag
kubectl exec -it deploy/kafka-cli -n crm-staging -- \
  kafka-consumer-groups.sh --bootstrap-server kafka:9092 \
  --describe --group <group>

# Peek DLQ
kubectl exec -it deploy/dlq-handler -n crm-staging -- \
  python -m services.dlq_handler.cli peek --topic <topic> --limit 5
```

### Essential Links

- **Grafana**: https://grafana.crm-staging.example.com
- **PagerDuty**: https://example.pagerduty.com
- **Incident Tracker**: https://example.atlassian.net/jira/projects/INC
- **Runbook**: `docs/runbook.md`
- **Compliance**: `docs/compliance-self-review.md`
- **Architecture**: `docs/architecture/`

### Emergency Contacts

- **On-Call Primary**: PagerDuty
- **On-Call Secondary**: PagerDuty
- **Architect**: PagerDuty (escalation)
- **Security Team**: security@example.com
- **DBA Team**: dba@example.com
- **Platform Team**: platform@example.com

---

**Remember**: Stay calm, follow the runbook, document everything, and escalate when needed. You're not expected to solve every problem alone.
