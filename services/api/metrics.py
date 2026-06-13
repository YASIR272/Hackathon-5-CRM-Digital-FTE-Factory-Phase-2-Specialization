"""Prometheus RED metrics for the API (T030).

Exposes Request rate / Error rate / Duration via the default
``prometheus_client`` registry, which ``main.py`` mounts at ``/metrics``.

Metric names are deliberately stable because the observability smoke test
(``tests/e2e/obs_smoke/smoke.py``) and the on-call playbook reference
``http_server_requests_total{service="api"}`` by name. Renaming these
breaks the T030/T067 freshness probe — change the smoke test in lockstep.

Cardinality discipline
----------------------
The ``path`` label uses the **route template** (e.g. ``/customers/{id}``)
rather than the raw URL, so a flood of distinct IDs cannot explode the
time-series count. Requests that do not match any mounted route are bucketed
under ``path="<unmatched>"`` for the same reason.
"""

from __future__ import annotations

import time

from prometheus_client import Counter, Histogram
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

# A constant label so multi-service Prometheus queries can select this service
# without relying on the scrape ``job`` label (which the smoke test does not
# control). Matches the OTel ``service.name`` resource attribute set in main.py.
_SERVICE = "api"

REQUESTS_TOTAL = Counter(
    "http_server_requests_total",
    "Total HTTP requests handled by the API.",
    labelnames=("service", "method", "path", "status"),
)

REQUEST_LATENCY = Histogram(
    "http_server_request_duration_seconds",
    "HTTP request latency in seconds.",
    labelnames=("service", "method", "path"),
    # Buckets tuned for a JSON CRUD API: sub-ms is noise, >5s is an SLO breach.
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

IN_PROGRESS = Counter(
    "http_server_requests_inflight_total",
    "Requests accepted by the metrics middleware (in-flight counter).",
    labelnames=("service",),
)


def _route_template(request: Request) -> str:
    """Return the matched route path template, or a low-cardinality fallback.

    Starlette only populates ``request.scope['route']`` after routing, so this
    must be read *after* ``call_next``. ``Mount`` sub-apps (e.g. the /metrics
    ASGI app) expose a ``path`` attribute instead of ``path_format``.
    """
    route = request.scope.get("route")
    if route is not None:
        path_format = getattr(route, "path_format", None) or getattr(
            route, "path", None
        )
        if path_format:
            return path_format
    return "<unmatched>"


class PrometheusMiddleware:
    """Pure-ASGI middleware that records RED metrics for every request.

    Implemented at the ASGI layer (not ``BaseHTTPMiddleware``) so it observes
    the real response status even when a downstream handler streams or raises,
    and so it does not interfere with the request body for other middleware.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        IN_PROGRESS.labels(service=_SERVICE).inc()
        method = scope.get("method", "UNKNOWN")
        start = time.perf_counter()
        status_holder = {"code": 500}

        async def send_wrapper(message) -> None:
            if message["type"] == "http.response.start":
                status_holder["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - start
            request = Request(scope)
            path = _route_template(request)
            REQUESTS_TOTAL.labels(
                service=_SERVICE,
                method=method,
                path=path,
                status=str(status_holder["code"]),
            ).inc()
            REQUEST_LATENCY.labels(
                service=_SERVICE, method=method, path=path
            ).observe(elapsed)
