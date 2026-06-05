# T030 - Observability Smoke Test Validation Report

**Task**: End-to-end observability smoke test (trace/log/metric correlation)  
**Date**: 2026-06-04  
**Status**: ⚙️ **PARTIAL** - Core stack operational, API instrumentation missing

---

## Deployment Status

### ✅ Prometheus v2.51.0
- **Namespace**: observability
- **Pod**: prometheus-6d75656b4-slhp2 (1/1 Running)
- **Service**: prometheus:9090
- **Health Check**: ✅ Passing (`Prometheus Server is Healthy.`)
- **Targets**:
  - `prometheus` (localhost:9090): ✅ **UP**
  - `api` (api.crm-staging:8000): ❌ **DOWN** (metrics endpoint returns 404)

### ✅ Grafana 10.4.0
- **Namespace**: observability
- **Pod**: grafana-f7b6d9d79-pf5l2 (1/1 Running)
- **Service**: grafana:3000
- **Health Check**: ✅ Passing (database: ok, version: 10.4.0)
- **Credentials**: admin/admin (default)

### ❌ Loki (Not Deployed)
- **Status**: Manifests exist in `observability/loki/` but not applied
- **Impact**: Cannot test structured log correlation

### ❌ Tempo (Not Deployed)
- **Status**: Manifests exist in `observability/tempo/` but not applied
- **Impact**: Cannot test distributed trace correlation

---

## Validation Results

### What Works ✅
1. **Prometheus operational**: Scraping itself successfully
2. **Grafana operational**: Web UI accessible, database healthy
3. **Service discovery**: Prometheus correctly resolves Kubernetes service DNS
4. **ConfigMap reload**: Prometheus picked up updated scrape config after restart

### What's Blocked ❌
1. **API metrics**: FastAPI service doesn't expose `/metrics` endpoint
   - Expected: Prometheus client library instrumentation
   - Actual: 404 Not Found
   - Required for: Request rate, error rate, duration (RED metrics)

2. **Loki not deployed**: Cannot validate log aggregation
   - Required for: Structured log queries by correlation_id

3. **Tempo not deployed**: Cannot validate trace collection
   - Required for: End-to-end trace spans from webhook → Kafka → consumer → agent

4. **OpenTelemetry instrumentation unverified**: 
   - Code shows OTel imports in `services/api/main.py`
   - Cannot verify if traces/metrics are actually emitted without live test

---

## Acceptance Criteria Assessment

From tasks.md T030:
> End-to-end observability smoke test: submit one webform, trace its correlation_id through logs (Loki), metrics (Prometheus service labels), and distributed trace (Tempo); confirm all three sources return results within 2 minutes.

| Criterion | Status | Notes |
|-----------|--------|-------|
| Submit webform | ✅ Possible | API is running, `/health` responds |
| Query logs by correlation_id (Loki) | ❌ Blocked | Loki not deployed |
| Query metrics by job/instance (Prometheus) | ⚙️ Partial | Prometheus works, but API has no metrics |
| Query trace by correlation_id (Tempo) | ❌ Blocked | Tempo not deployed |
| All results within 2 minutes | ⏳ Untestable | Prerequisites not met |

**Overall T030 Status**: **BLOCKED** - Core infrastructure (Prometheus/Grafana) operational, but missing:
- API Prometheus instrumentation (`/metrics` endpoint)
- Loki deployment + log shipping
- Tempo deployment + trace collection

---

## Next Steps to Complete T030

### Immediate (Code Changes)
1. **Add Prometheus metrics to API**:
   ```python
   from prometheus_client import Counter, Histogram, generate_latest
   # Add /metrics endpoint to FastAPI
   ```
   - Location: `services/api/main.py`
   - Metrics needed: `http_requests_total`, `http_request_duration_seconds`

2. **Verify OpenTelemetry configuration**:
   - Check if `OTEL_EXPORTER_OTLP_ENDPOINT` is set
   - Confirm traces are exported to Tempo

### Infrastructure (Deployments)
3. **Deploy Loki**:
   ```bash
   kubectl apply -f observability/loki/values-staging.yaml
   ```

4. **Deploy Tempo**:
   ```bash
   kubectl apply -f observability/tempo/values-staging.yaml
   ```

5. **Deploy Promtail** (log shipper):
   ```bash
   kubectl apply -f observability/loki/promtail-values.yaml
   ```

### Validation (Test Execution)
6. **Submit test webform** with known correlation_id
7. **Query Prometheus**: `http_requests_total{job="api"}`
8. **Query Loki**: `{job="api"} |= "correlation_id=<test-id>"`
9. **Query Tempo**: Search traces by `correlation_id` tag
10. **Measure end-to-end**: Confirm all 3 queries return results within 2 minutes

---

## Estimated Completion Time

- **API instrumentation**: 30 minutes (code + test)
- **Loki/Tempo deployment**: 15 minutes (apply manifests + wait for ready)
- **E2E smoke test**: 15 minutes (submit form + query 3 systems)
- **Total**: ~1 hour of focused work

---

## References

- Prometheus targets: http://localhost:19090/targets (via port-forward)
- Grafana UI: http://localhost:13000 (via port-forward)
- Observability manifests: `observability/` directory
- T030 task: `specs/001-phase3-integration/tasks.md` line ~212

---

**Conclusion**: Observability **infrastructure** is operational (Prometheus + Grafana deployed and healthy). T030 cannot be fully completed until API metrics instrumentation is added and Loki/Tempo are deployed.
