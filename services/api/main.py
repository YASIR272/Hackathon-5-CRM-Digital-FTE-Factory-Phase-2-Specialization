"""CRM Digital FTE Factory - FastAPI Service."""

import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from starlette.middleware.base import BaseHTTPMiddleware
from config import settings
from logger import logger
from routers import (
    health_router,
    customers_router,
    tickets_router,
    users_router,
    webform_router,
)
from middleware import request_logging_middleware
from metrics import PrometheusMiddleware
from exceptions import (
    http_exception_handler,
    validation_exception_handler,
    internal_exception_handler,
)
from utils import get_orchestrator  # TODO: Wire orchestrator into endpoints

# T030: Prometheus metrics endpoint
from prometheus_client import make_asgi_app

# OTel bootstrap (T026). _shared lives two levels above this file at repo
# root; we add it to sys.path so `services._shared.otel` resolves whether
# uvicorn was started from the api/ dir or the repo root.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

try:
    from services._shared.otel import (
        configure_tracing,
        instrument_fastapi,
        instrument_httpx,
    )
    from services._shared.otel.instrument import install_log_filter
    _OTEL_AVAILABLE = True
except ImportError as _otel_exc:  # pragma: no cover - defensive
    logger.warning("OTel shared lib unavailable: %s", _otel_exc)
    _OTEL_AVAILABLE = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    logger.info("API starting: %s v%s", settings.app_name, settings.app_version)
    yield
    logger.info("API shutting down: %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    lifespan=lifespan,
)

app.include_router(health_router)
app.include_router(customers_router, prefix="/customers", tags=["customers"])
app.include_router(tickets_router, prefix="/tickets", tags=["tickets"])
app.include_router(users_router, prefix="/users", tags=["users"])
app.include_router(webform_router)  # T034: POST /api/webform (path is router-owned)

# T030: RED-metrics middleware (pure ASGI; outermost so it sees every request,
# including ones short-circuited by later middleware). Added before the logging
# middleware so it wraps it — Starlette applies add_middleware in reverse order.
app.add_middleware(PrometheusMiddleware)
app.add_middleware(BaseHTTPMiddleware, dispatch=request_logging_middleware)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, internal_exception_handler)

if _OTEL_AVAILABLE:
    configure_tracing(service_name="api")
    instrument_fastapi(app)
    instrument_httpx()
    install_log_filter()

# T030: Mount Prometheus metrics endpoint at /metrics
# This exposes RED metrics (Request rate, Error rate, Duration) for Prometheus scraping
metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)
