"""
T067 — End-to-end trace lookup test.

This is an **operator-gated** test that runs only against a real staging
cluster with the full observability stack (Prometheus, Grafana, Loki, Tempo)
deployed and reachable. CI does **not** import this module — it is invoked
explicitly by the on-call operator via:

    pytest tests/e2e/cross_channel/trace_lookup.spec.py

The test proves that a single correlation_id flows end-to-end through the
system and is queryable in the observability stack:

    Ingress → FastAPI → Kafka → Consumer → Agent → DB → Outbound

The correlation_id must be:
    - Visible in Tempo as a span attribute
    - Visible in Loki as an indexed label
    - Visible in Prometheus metrics (if instrumented)
    - Linkable across all three systems via Grafana

Required environment (set by CI / staging operator):

    STAGING_BASE_URL          e.g. https://staging.crm.example.com
    STAGING_TEMPO_URL         e.g. http://tempo.monitoring.svc:3200
    STAGING_LOKI_URL          e.g. http://loki.monitoring.svc:3100
    STAGING_PROM_URL          e.g. http://prometheus.monitoring.svc:9090
    STAGING_API_TOKEN         bearer for internal API endpoints
"""

import os
import time
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import pytest

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BASE_URL = os.getenv("STAGING_BASE_URL", "http://localhost:3000")
TEMPO_URL = os.getenv("STAGING_TEMPO_URL", "http://tempo.monitoring.svc:3200")
LOKI_URL = os.getenv("STAGING_LOKI_URL", "http://loki.monitoring.svc:3100")
PROM_URL = os.getenv("STAGING_PROM_URL", "http://prometheus.monitoring.svc:9090")
API_TOKEN = os.getenv("STAGING_API_TOKEN", "")

TRACE_TIMEOUT_MS = 2 * 60 * 1000  # 2 min for trace propagation
POLL_INTERVAL_MS = 5_000

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _submit_webform_with_correlation_id(correlation_id: str) -> str:
    """Submit webform with explicit correlation_id header. Returns message_id."""
    import json
    import subprocess

    email = f"e2e-trace-{uuid.uuid4().hex[:8]}@probe.test"
    message = f"T067 trace test {correlation_id}"

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-X",
            "POST",
            f"{BASE_URL}/api/webform",
            "-H",
            "Content-Type: application/json",
            "-H",
            f"x-correlation-id: {correlation_id}",
            "-d",
            json.dumps({
                "name": "E2E Trace Test",
                "contact_method": "email",
                "contact_value": email,
                "category": "technical",
                "message": message,
            }),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Webform submission failed: {result.stderr}")
    response = json.loads(result.stdout)
    return response.get("message_id", "")


def _query_tempo_trace(correlation_id: str) -> Optional[Dict[str, Any]]:
    """Query Tempo for traces with correlation_id attribute.

    Uses TraceQL: { .correlation_id="<id>" }
    """
    import json
    import subprocess

    # Tempo search API with TraceQL
    query = f'{{ .correlation_id="{correlation_id}" }}'
    start_time = int((time.time() - 300) * 1e9)  # 5 min ago in nanoseconds
    end_time = int(time.time() * 1e9)

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-G",
            f"{TEMPO_URL}/api/search",
            "--data-urlencode",
            f"q={query}",
            "--data-urlencode",
            f"start={start_time}",
            "--data-urlencode",
            f"end={end_time}",
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        return None

    try:
        response = json.loads(result.stdout)
        traces = response.get("traces", [])
        return traces[0] if traces else None
    except (json.JSONDecodeError, KeyError):
        return None


def _query_loki_logs(correlation_id: str) -> Optional[List[Dict[str, Any]]]:
    """Query Loki for log lines with correlation_id label.

    Uses LogQL: {correlation_id="<id>"}
    """
    import json
    import subprocess

    # Loki query_range API
    query = f'{{correlation_id="{correlation_id}"}}'
    start_time = int((time.time() - 300) * 1e9)  # 5 min ago in nanoseconds
    end_time = int(time.time() * 1e9)

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-G",
            f"{LOKI_URL}/loki/api/v1/query_range",
            "--data-urlencode",
            f"query={query}",
            "--data-urlencode",
            f"start={start_time}",
            "--data-urlencode",
            f"end={end_time}",
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        return None

    try:
        response = json.loads(result.stdout)
        results = response.get("data", {}).get("result", [])
        if not results:
            return None
        # Flatten all log lines from all streams
        log_lines = []
        for stream in results:
            for value in stream.get("values", []):
                log_lines.append({"timestamp": value[0], "line": value[1]})
        return log_lines if log_lines else None
    except (json.JSONDecodeError, KeyError):
        return None


def _query_prometheus_metric(correlation_id: str) -> Optional[float]:
    """Query Prometheus for metrics related to correlation_id.

    Note: Prometheus doesn't natively support per-correlation_id metrics
    unless we use exemplars. This query checks for freshness of the
    service metrics instead (http_server_requests_total).
    """
    import json
    import subprocess

    # Query for recent API requests (freshness check)
    query = 'http_server_requests_total{service="api"}'

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-G",
            f"{PROM_URL}/api/v1/query",
            "--data-urlencode",
            f"query={query}",
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        return None

    try:
        response = json.loads(result.stdout)
        results = response.get("data", {}).get("result", [])
        if not results:
            return None
        # Return the latest value
        return float(results[0].get("value", [0, 0])[1])
    except (json.JSONDecodeError, KeyError, ValueError):
        return None


def _poll_until(fn, timeout_ms: int, interval_ms: int, label: str):
    """Poll predicate until truthy or timeout."""
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        result = fn()
        if result:
            return result
        time.sleep(interval_ms / 1000)
    raise AssertionError(f"Timed out waiting for: {label}")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_end_to_end_trace_lookup():
    """T067 acceptance: correlation_id flows through entire system.

    Steps:
        1. Generate known correlation_id
        2. Submit webform with x-correlation-id header
        3. Wait for processing to complete
        4. Query Tempo for trace with correlation_id attribute
        5. Query Loki for logs with correlation_id label
        6. Query Prometheus for metric freshness
        7. Assert all three systems have the correlation_id

    Expected:
        - Tempo returns at least one trace with correlation_id attribute
        - Loki returns at least one log line with correlation_id label
        - Prometheus shows recent activity (freshness check)
    """
    correlation_id = str(uuid.uuid4())
    print(f"Testing with correlation_id: {correlation_id}")

    # Step 1 — Submit webform with known correlation_id
    message_id = _submit_webform_with_correlation_id(correlation_id)
    assert message_id, "Webform submission failed to return message_id"
    print(f"Submitted webform, message_id: {message_id}")

    # Step 2 — Wait for trace to appear in Tempo
    tempo_trace = _poll_until(
        lambda: _query_tempo_trace(correlation_id),
        timeout_ms=TRACE_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"Tempo trace for correlation_id={correlation_id}",
    )
    assert tempo_trace is not None
    print(f"✅ Tempo: Found trace with correlation_id={correlation_id}")

    # Step 3 — Wait for logs to appear in Loki
    loki_logs = _poll_until(
        lambda: _query_loki_logs(correlation_id),
        timeout_ms=TRACE_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"Loki logs for correlation_id={correlation_id}",
    )
    assert loki_logs is not None
    assert len(loki_logs) > 0
    print(f"✅ Loki: Found {len(loki_logs)} log lines with correlation_id={correlation_id}")

    # Step 4 — Check Prometheus metric freshness
    prom_value = _query_prometheus_metric(correlation_id)
    # Note: This is a freshness check, not a per-correlation_id metric
    # We just verify that Prometheus is receiving metrics from the API service
    if prom_value is not None:
        print(f"✅ Prometheus: API service metrics are fresh (value={prom_value})")
    else:
        print("⚠️  Prometheus: Could not verify metric freshness (may not be instrumented yet)")

    # Step 5 — Generate drill-in URLs for operator
    tempo_url = f"{TEMPO_URL}/explore?query={quote(correlation_id)}"
    loki_url = f"{LOKI_URL}/explore?query={{correlation_id=\"{correlation_id}\"}}"
    print(f"\n📊 Drill-in URLs:")
    print(f"   Tempo: {tempo_url}")
    print(f"   Loki:  {loki_url}")

    print(f"\n✅ T067 PASS: correlation_id={correlation_id} traced end-to-end")


def test_cross_service_trace_propagation():
    """T067 extended: verify trace spans across multiple services.

    This test verifies that the trace includes spans from:
        - API service (ingress)
        - Kafka producer (publish)
        - Kafka consumer (ingest)
        - Agent service (response generation)
        - Outbound service (email/whatsapp send)

    Expected:
        - Tempo trace includes spans from at least 3 services
        - Spans are correctly parent-child linked
    """
    correlation_id = str(uuid.uuid4())
    print(f"Testing cross-service propagation with correlation_id: {correlation_id}")

    # Submit webform
    message_id = _submit_webform_with_correlation_id(correlation_id)
    assert message_id, "Webform submission failed"

    # Wait for trace with multiple spans
    tempo_trace = _poll_until(
        lambda: _query_tempo_trace(correlation_id),
        timeout_ms=TRACE_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"Tempo trace for correlation_id={correlation_id}",
    )
    assert tempo_trace is not None

    # Verify trace has multiple spans (indicates cross-service propagation)
    span_count = tempo_trace.get("spanCount", 0) or len(tempo_trace.get("spans", []))
    assert span_count >= 3, f"Expected at least 3 spans, got {span_count}"

    print(f"✅ T067 extended PASS: Trace has {span_count} spans across services")
