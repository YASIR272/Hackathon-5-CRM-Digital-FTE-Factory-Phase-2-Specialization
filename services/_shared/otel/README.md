# Shared OTel library (T026)

Single import surface for OpenTelemetry across every Phase 3 Python
service. Wires the SDK exporter at `tempo.monitoring.svc.cluster.local:4317`
(provisioned by T025) and propagates a single `correlation_id` across
HTTP, Kafka, agent-tool calls, and log lines.

## Public API

| Name | Purpose |
|---|---|
| `OTelSettings` | pydantic-settings model. Reads `OTEL_*` env vars. |
| `configure_tracing(service_name, settings=None)` | Idempotent SDK bootstrap. Returns `True` if it just configured, `False` if already configured / disabled / SDK missing. |
| `current_correlation_id()` | Read the active correlation_id from any code path. Returns `None` if unset. |
| `set_correlation_id(value)` | Write the correlation_id (generates UUID4 if `None`/empty). Mirrors into OTel baggage. |
| `instrument_fastapi(app)` | Wraps a FastAPI app + adds the correlation-ID middleware. |
| `instrument_kafka()` | Auto-instruments aiokafka producers + consumers. |
| `instrument_httpx()` | Auto-instruments httpx async + sync clients. |
| `traced_tool(name=None)` | Decorator for OpenAI Agents-SDK tool functions. Passthrough if SDK is missing. |
| `install_log_filter(logger=None)` | Attach `CorrelationIdLogFilter` so JSON logs carry `correlation_id`. |

## Wiring contract

Every service entrypoint MUST:

1. Call `configure_tracing(service_name="<svc>")` once at startup.
2. Call the matching `instrument_*` helper for every framework it uses.
3. Call `install_log_filter()` so log lines carry `correlation_id`.

```python
# services/api/main.py
configure_tracing(service_name="api")
instrument_fastapi(app)
instrument_httpx()
install_log_filter()

# services/kafka-consumer/main.py
configure_tracing(service_name="kafka-consumer")
instrument_kafka()
instrument_httpx()
install_log_filter()

# Agent tool function
@traced_tool("crm.intent")
async def classify_intent(text: str) -> str:
    ...
```

## Environment variables

| Var | Default | Notes |
|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://tempo.monitoring.svc.cluster.local:4317` | gRPC OTLP receiver from T025. |
| `OTEL_EXPORTER_OTLP_INSECURE` | `true` | TLS terminates at the cluster ingress; in-cluster traffic is HTTP. |
| `OTEL_TRACES_SAMPLER` | `parentbased_always_on` | Staging is 100%; Phase 4 will drop to a ratio. |
| `OTEL_DEPLOYMENT_ENVIRONMENT` | `staging` | Resource attribute attached to every span. |
| `OTEL_SDK_DISABLED` | `false` | Set `true` to short-circuit bootstrap (used by unit tests). |

## Correlation-ID propagation

```
Inbound HTTP    --x-correlation-id-->   correlation_id_middleware  -->  ContextVar
                       (header)                                         + OTel baggage
                                                                          |
                                                                          v
              --baggage--> instrumented httpx call to next service ---|
              --header --> Kafka producer (header `correlation_id`)  ---|
                                                                          |
                                                                          v
                                       Kafka consumer middleware  --> ContextVar
                                                                       + OTel baggage
```

The header name (`x-correlation-id`) and baggage key (`correlation_id`)
are both module-level constants in `bootstrap.py`. Promtail (T024) lifts
the same key from JSON log lines into a Loki label, and Tempo's
`tracesToLogsV2` mapping (T025 datasource.yaml) uses the same key as the
deep-link tag — so the three signals share one identifier end-to-end.

## Test surface

`services/_shared/tests/test_otel_bootstrap.py` (12 cases) and
`services/_shared/tests/test_otel_instrument.py` (10 cases) exercise the
public API without requiring the OTel SDK to be installed in the test
environment. The bootstrap module is import-safe by construction: every
optional OTel import is wrapped in `try/except ImportError` and emits a
warning rather than raising.

## Open follow-ups

- T030: end-to-end obs smoke test that exercises the full correlation_id
  loop across all three signals.
- Per-service requirements.txt updates for kafka-consumer, gmail-integration,
  whatsapp-integration when those service skeletons gain real code.
- Production sampler tuning (Phase 4): drop to
  `parentbased_traceidratio=0.1` once the trace volume ramp is measured.
