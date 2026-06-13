"""OpenTelemetry SDK bootstrap (T026).

A single ``configure_tracing(service_name=...)`` call is all every service
entrypoint needs. The function is idempotent — re-invocation is a no-op
so reload-style dev loops do not stack exporters.

Correlation-ID semantics
------------------------

We carry a single ``correlation_id`` UUID on every request. It is the
join key across the three pillars (Prometheus exemplars, Loki labels via
T024 promtail, Tempo span attributes via T025).

The ID lives in two places:

1. ``ContextVar`` — pure-Python, available to logging filters and any
   non-OTel code path.
2. ``OpenTelemetry baggage`` — propagates over the wire (HTTP, Kafka)
   automatically when the matching ``instrument_*`` helpers wrap the
   client/server.

The two are kept in sync by ``set_correlation_id`` and the FastAPI
middleware in ``instrument.py``.
"""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# Single source of truth for the active correlation_id. Logging filters
# read this; FastAPI middleware writes it; instrumented HTTP/Kafka clients
# also write it from incoming baggage so downstream spans share the ID.
_correlation_id_var: ContextVar[Optional[str]] = ContextVar(
    "crm_correlation_id", default=None
)

# Module-level guard — prevents the second `configure_tracing` call from
# adding a duplicate BatchSpanProcessor (which would 2x the OTLP traffic).
_configured: bool = False


CORRELATION_ID_BAGGAGE_KEY = "correlation_id"
CORRELATION_ID_HEADER = "x-correlation-id"


class OTelSettings(BaseSettings):
    """Env-driven OTel config; matches the contract documented in T025 README."""

    model_config = SettingsConfigDict(
        env_prefix="OTEL_",
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    # Default points at the Tempo Service installed by T025.
    exporter_otlp_endpoint: str = Field(
        default="http://tempo.monitoring.svc.cluster.local:4317",
        description="OTLP/gRPC endpoint for span export.",
    )
    exporter_otlp_protocol: str = Field(default="grpc")
    exporter_otlp_insecure: bool = Field(default=True)

    # Sampler — staging defaults to 100%; production wiring in Phase 4
    # will drop to a parentbased_traceidratio with ratio < 1.
    traces_sampler: str = Field(default="parentbased_always_on")
    traces_sampler_arg: float = Field(default=1.0)

    # Resource attributes attached to every span.
    deployment_environment: str = Field(default="staging")

    # Disable the SDK entirely for unit tests via OTEL_SDK_DISABLED=true.
    sdk_disabled: bool = Field(default=False)


def current_correlation_id() -> Optional[str]:
    """Return the correlation_id active in the current logical context."""

    return _correlation_id_var.get()


def set_correlation_id(value: Optional[str]) -> str:
    """Set the active correlation_id and mirror it into OTel baggage.

    Returns the value actually set (a freshly generated UUID4 if ``value``
    is None or empty). Safe to call from any code path; the OTel mirror
    is best-effort and silently no-ops if the SDK is not installed.
    """

    final = value or str(uuid.uuid4())
    _correlation_id_var.set(final)

    try:
        from opentelemetry import baggage, context

        ctx = baggage.set_baggage(CORRELATION_ID_BAGGAGE_KEY, final)
        context.attach(ctx)
    except ImportError:
        # OTel not installed — context-var is still authoritative for
        # logging filters and any cross-thread propagation we control.
        pass

    return final


def configure_tracing(service_name: str, settings: Optional[OTelSettings] = None) -> bool:
    """Idempotent OTel SDK bootstrap.

    Returns ``True`` if tracing was just configured by this call, ``False``
    if it was already configured (or disabled via ``OTEL_SDK_DISABLED``).

    Designed to be called once at service startup. ``service_name`` is the
    only required argument — every other dial reads from
    ``OTelSettings`` (env-driven).
    """

    global _configured

    if _configured:
        return False

    cfg = settings or OTelSettings()

    if cfg.sdk_disabled:
        logger.info("OTel SDK disabled via OTEL_SDK_DISABLED — skipping bootstrap.")
        _configured = True
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError as exc:
        logger.warning(
            "OpenTelemetry SDK not installed; tracing disabled. (%s)", exc,
        )
        _configured = True
        return False

    resource = Resource.create(
        {
            "service.name": service_name,
            "deployment.environment": cfg.deployment_environment,
            "service.namespace": "crm-phase3",
        }
    )

    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(
        endpoint=cfg.exporter_otlp_endpoint,
        insecure=cfg.exporter_otlp_insecure,
    )
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

    logger.info(
        "OTel tracing configured: service=%s endpoint=%s",
        service_name,
        cfg.exporter_otlp_endpoint,
    )
    _configured = True
    return True


def _reset_for_tests() -> None:
    """Test-only escape hatch — undoes the idempotency latch."""

    global _configured
    _configured = False
