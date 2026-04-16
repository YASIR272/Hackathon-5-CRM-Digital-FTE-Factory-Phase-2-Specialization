"""CRM Digital FTE Factory - FastAPI Service."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from starlette.middleware.base import BaseHTTPMiddleware
from config import settings
from routers import health_router, customers_router, tickets_router, users_router
from middleware import request_logging_middleware
from exceptions import (
    http_exception_handler,
    validation_exception_handler,
    internal_exception_handler,
)
from utils import get_orchestrator  # TODO: Wire orchestrator into endpoints


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    print(f"API started: {settings.app_name} v{settings.app_version}")
    yield
    print("API shutting down.")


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

app.add_middleware(BaseHTTPMiddleware, dispatch=request_logging_middleware)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, internal_exception_handler)
