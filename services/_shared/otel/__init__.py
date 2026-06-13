"""OpenTelemetry bootstrap + instrumentation helpers (T026).

Public surface:

- ``OTelSettings`` — pydantic-settings model driven by ``OTEL_*`` env vars.
- ``configure_tracing`` — one-call bootstrap; idempotent.
- ``instrument_fastapi`` — wraps a FastAPI app + injects correlation_id middleware.
- ``instrument_kafka`` — wraps aiokafka producer/consumer with span propagation.
- ``instrument_httpx`` — wraps httpx.AsyncClient calls (used by agent tools).
- ``traced_tool`` — decorator for OpenAI Agents-SDK tool functions.
- ``current_correlation_id`` — read the active correlation_id from any code path.

The whole module is import-safe even if opentelemetry is not installed —
imports of optional instrumentation libs are deferred until the
matching ``instrument_*`` call. This lets unit tests run without the
full OTel stack on the path.
"""

from services._shared.otel.bootstrap import (
    OTelSettings,
    configure_tracing,
    current_correlation_id,
    set_correlation_id,
)
from services._shared.otel.instrument import (
    instrument_fastapi,
    instrument_httpx,
    instrument_kafka,
    traced_tool,
)

__all__ = [
    "OTelSettings",
    "configure_tracing",
    "current_correlation_id",
    "instrument_fastapi",
    "instrument_httpx",
    "instrument_kafka",
    "set_correlation_id",
    "traced_tool",
]
