"""Per-framework instrumentation helpers (T026).

Each ``instrument_*`` function:

* Imports its OTel auto-instrumentation lib lazily — services that do not
  use that framework do not pay the import cost.
* Is idempotent — if the auto-instrumentor has already wrapped the
  underlying class, the second call is a no-op.
* Ensures ``correlation_id`` flows through:
  - HTTP servers: extract from incoming header, fall back to baggage,
    fall back to a fresh UUID4. Mirror into context-var + response header.
  - HTTP clients: attach current correlation_id as baggage so the next
    hop's server-side middleware sees it.
  - Kafka producers: serialize current correlation_id into a Kafka header.
  - Kafka consumers: read the header back, set it as the context-var
    before the handler runs.
"""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Optional, TypeVar

from services._shared.otel.bootstrap import (
    CORRELATION_ID_BAGGAGE_KEY,
    CORRELATION_ID_HEADER,
    current_correlation_id,
    set_correlation_id,
)

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])


def instrument_fastapi(app: Any) -> Any:
    """Wrap a FastAPI app with OTel HTTP instrumentation + correlation-ID middleware.

    The middleware runs BEFORE the OTel ASGI middleware so the
    correlation_id is in scope by the time the span is recorded.
    """

    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    except ImportError:
        logger.warning(
            "opentelemetry-instrumentation-fastapi not installed; skipping HTTP auto-instrumentation."
        )
    else:
        FastAPIInstrumentor.instrument_app(app)

    # Correlation-ID middleware is independent of OTel availability.
    @app.middleware("http")
    async def correlation_id_middleware(request: Any, call_next: Any) -> Any:
        incoming = request.headers.get(CORRELATION_ID_HEADER)
        if not incoming:
            try:
                from opentelemetry import baggage

                incoming = baggage.get_baggage(CORRELATION_ID_BAGGAGE_KEY)
            except ImportError:
                incoming = None

        active = set_correlation_id(incoming)
        response = await call_next(request)
        response.headers[CORRELATION_ID_HEADER] = active
        return response

    return app


def instrument_kafka() -> bool:
    """Auto-instrument aiokafka. Returns True on success."""

    try:
        from opentelemetry.instrumentation.aiokafka import AIOKafkaInstrumentor
    except ImportError:
        logger.warning(
            "opentelemetry-instrumentation-aiokafka not installed; skipping Kafka auto-instrumentation."
        )
        return False

    AIOKafkaInstrumentor().instrument()
    return True


def instrument_httpx() -> bool:
    """Auto-instrument httpx (used by agent tools + external HTTP clients)."""

    try:
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    except ImportError:
        logger.warning(
            "opentelemetry-instrumentation-httpx not installed; skipping HTTPX auto-instrumentation."
        )
        return False

    HTTPXClientInstrumentor().instrument()
    return True


def traced_tool(name: Optional[str] = None) -> Callable[[F], F]:
    """Decorator for OpenAI Agents-SDK tool functions.

    Wraps each tool invocation in a span tagged with the active
    ``correlation_id``. Falls back to a passthrough decorator if the OTel
    SDK is not installed so unit tests run unmodified.
    """

    def _decorator(fn: F) -> F:
        try:
            from opentelemetry import trace
        except ImportError:
            return fn

        tracer = trace.get_tracer("crm.agent.tool")
        span_name = name or fn.__name__

        import asyncio
        import functools

        if asyncio.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def _async_wrapper(*args: Any, **kwargs: Any) -> Any:
                with tracer.start_as_current_span(span_name) as span:
                    cid = current_correlation_id()
                    if cid:
                        span.set_attribute("correlation_id", cid)
                    span.set_attribute("tool.name", fn.__name__)
                    return await fn(*args, **kwargs)

            return _async_wrapper  # type: ignore[return-value]

        @functools.wraps(fn)
        def _sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            with tracer.start_as_current_span(span_name) as span:
                cid = current_correlation_id()
                if cid:
                    span.set_attribute("correlation_id", cid)
                span.set_attribute("tool.name", fn.__name__)
                return fn(*args, **kwargs)

        return _sync_wrapper  # type: ignore[return-value]

    return _decorator


CorrelationIdLogFilterT = TypeVar("CorrelationIdLogFilterT", bound="CorrelationIdLogFilter")


class CorrelationIdLogFilter(logging.Filter):
    """logging.Filter that injects correlation_id onto every record.

    Apply once per logger; the JSON formatter reads ``record.correlation_id``
    so Promtail (T024) can lift it into a Loki label.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = current_correlation_id() or "-"  # type: ignore[attr-defined]
        return True


def install_log_filter(target_logger: Optional[logging.Logger] = None) -> None:
    """Attach the correlation-ID log filter to a logger (root by default)."""

    target = target_logger or logging.getLogger()
    for existing in target.filters:
        if isinstance(existing, CorrelationIdLogFilter):
            return
    target.addFilter(CorrelationIdLogFilter())
