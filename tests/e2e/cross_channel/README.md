# Cross-Channel E2E Test Suite

**Purpose**: Operator-gated end-to-end tests that verify cross-channel identity resolution, unified customer memory, and observability correlation across all three channels (Gmail, WhatsApp, Web Form).

**Tasks**: T065, T066, T067

---

## Test Files

### `unified_memory.spec.py` (T065)
Tests that a single customer contacting via multiple channels results in a unified customer record with correct memory merging.

**Scenario**: One synthetic customer (same email + phone) contacts via:
1. Gmail (inbound email)
2. WhatsApp (inbound message)
3. Web Form (browser submission)

**Assertions**:
- Single customer_id across all three interactions
- All three tickets linked to same customer
- Interactions appear in chronological order
- Each interaction carries correct channel attribution
- Agent context includes cross-channel history

### `ambiguity.spec.py` (T066)
Tests identity resolution ambiguity detection and audit logging.

**Scenarios**:
1. **Shared-household phone**: Two customers with same phone, different emails → `split_and_flag` with `reason=shared_household_phone`
2. **Email typo near-match**: Signal email within Damerau-Levenshtein distance ≤ 2 → `split_and_flag` with `reason=email_typo_near_match`
3. **Cross-identifier conflict**: Email matches customer A, phone matches customer B → `split_and_flag` with `reason=email_phone_conflict`
4. **No identifiers**: Neither email nor phone provided → `split_and_flag` with `reason=no_identifiers`

**Assertions**:
- Audit log entry exists in `customer_identity_decisions` table
- Correct `decision` and `rule_fired` values
- No automatic merge for ambiguous cases

### `trace_lookup.spec.py` (T067)
Tests end-to-end observability correlation via `correlation_id`.

**Scenario**: Submit webform with known `correlation_id`, then verify it's traceable in:
1. **Tempo**: TraceQL query `{ .correlation_id="<id>" }` returns trace
2. **Loki**: LogQL query `{correlation_id="<id>"}` returns log lines
3. **Prometheus**: Metric freshness check (service is emitting metrics)

**Assertions**:
- Tempo returns at least one trace with correlation_id attribute
- Loki returns at least one log line with correlation_id label
- Trace includes spans from multiple services (API → Kafka → Consumer → Agent)

---

## Running the Tests

### Prerequisites

All tests require a **live staging cluster** with:
- All three channels deployed and healthy (Gmail, WhatsApp, Web Form)
- Full observability stack (Prometheus, Grafana, Loki, Tempo)
- Identity resolution audit logging enabled
- Database access for audit log queries (T066)

### Environment Variables

```bash
# Common
export STAGING_BASE_URL="https://staging.crm.example.com"
export STAGING_NAMESPACE="crm-staging"
export STAGING_API_TOKEN="<bearer-token>"

# T065 — Unified Memory
export STAGING_GMAIL_PROBE_API="https://gmail-probe.staging.example.com"
export STAGING_GMAIL_PROBE_TOKEN="<bearer-token>"
export STAGING_WHATSAPP_PROBE_API="https://whatsapp-probe.staging.example.com"
export STAGING_WHATSAPP_PROBE_TOKEN="<bearer-token>"
export STAGING_TWILIO_SANDBOX_NUMBER="whatsapp:+14155238886"

# T066 — Ambiguity
export STAGING_DB_HOST="postgres.crm-staging.svc"
export STAGING_DB_NAME="crm"
export STAGING_DB_USER="postgres"
export STAGING_DB_PASSWORD="<password>"

# T067 — Trace Lookup
export STAGING_TEMPO_URL="http://tempo.monitoring.svc:3200"
export STAGING_LOKI_URL="http://loki.monitoring.svc:3100"
export STAGING_PROM_URL="http://prometheus.monitoring.svc:9090"
```

### Run Commands

```bash
# Run all cross-channel tests
pytest tests/e2e/cross_channel/ -v

# Run individual tests
pytest tests/e2e/cross_channel/unified_memory.spec.py -v
pytest tests/e2e/cross_channel/ambiguity.spec.py -v
pytest tests/e2e/cross_channel/trace_lookup.spec.py -v

# Run specific scenario
pytest tests/e2e/cross_channel/ambiguity.spec.py::test_shared_household_phone -v
```

### Dependencies

```bash
# Python dependencies (not in main requirements.txt)
pip install pytest requests psycopg2-binary
```

---

## CI Integration

These tests are **operator-gated** and do NOT run automatically in CI. They must be invoked explicitly by the on-call operator after:
1. Staging cluster is provisioned
2. All channels are deployed and verified individually (T043, T054, T064)
3. Observability stack is healthy
4. External accounts are verified (T003)

The tests use the same `.spec.py` extension as T043/T054/T064 to signal operator-gating.

---

## Troubleshooting

### T065 — Unified Memory

**Symptom**: Customer record not unified across channels  
**Check**:
1. Identity resolver is running: `kubectl logs -n crm-staging -l app=api | grep identity.resolver`
2. Audit log shows resolution decisions: `SELECT * FROM customer_identity_decisions ORDER BY created_at DESC LIMIT 10;`
3. Email/phone normalization is consistent across channels

**Symptom**: Interactions not in chronological order  
**Check**: `created_at` timestamps in `interactions` table; verify system clocks are synchronized

### T066 — Ambiguity

**Symptom**: Audit log entry not found  
**Check**:
1. Audit logger is enabled: `kubectl get pods -n crm-staging -l app=api` → check logs for `identity.audit`
2. Database connection is healthy: `psql -h $STAGING_DB_HOST -U $STAGING_DB_USER -d $STAGING_DB_NAME -c "SELECT 1;"`
3. Migration 006 is applied: `SELECT * FROM customer_identity_decisions LIMIT 1;`

**Symptom**: Wrong `rule_fired` value  
**Check**: Resolver logic in `services/_shared/identity/resolver.py` matches T013/T015 spec

### T067 — Trace Lookup

**Symptom**: Tempo trace not found  
**Check**:
1. Tempo is reachable: `curl $STAGING_TEMPO_URL/ready`
2. OTel instrumentation is enabled: `kubectl logs -n crm-staging -l app=api | grep otel`
3. Correlation ID is propagated: `kubectl logs -n crm-staging -l app=api | grep correlation_id`

**Symptom**: Loki logs not found  
**Check**:
1. Loki is reachable: `curl $STAGING_LOKI_URL/ready`
2. Promtail is running: `kubectl get pods -n monitoring -l app=promtail`
3. Correlation ID is indexed: check `observability/loki/promtail-values.yaml` for `correlation_id` label extraction

**Symptom**: Prometheus metrics not fresh  
**Check**:
1. Prometheus is scraping: `curl $STAGING_PROM_URL/api/v1/targets`
2. ServiceMonitors are applied: `kubectl get servicemonitor -n crm-staging`
3. API service is exposing `/metrics`: `curl http://api.crm-staging.svc:8000/metrics`

---

## Related Artifacts

- **Spec**: `specs/001-phase3-integration/spec.md` (US4, US6)
- **Plan**: `specs/001-phase3-integration/plan.md` (M5 — Cross-Channel)
- **Tasks**: `specs/001-phase3-integration/tasks.md` (T065-T067)
- **Identity Resolver**: `services/_shared/identity/resolver.py` (T013)
- **Identity Architecture**: `docs/architecture/identity-resolution.md` (T015)
- **Audit Logger**: `services/_shared/identity/audit_logger.py` (T013 extension)
- **OTel Instrumentation**: `services/_shared/otel/` (T026)
- **Observability Stack**: `observability/` (T024-T026)
- **Runbook**: `docs/runbook.md` (T055, T063)
