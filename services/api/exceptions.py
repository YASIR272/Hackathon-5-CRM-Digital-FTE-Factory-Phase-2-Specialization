"""Custom exception handlers for FastAPI."""

from fastapi import Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


async def http_exception_handler(request: Request, exc: HTTPException):
    """Handle HTTPException (e.g. 404 Not Found)."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handle Pydantic request validation errors (422)."""
    return JSONResponse(
        status_code=422,
        content={"detail": "Validation error", "errors": exc.errors()},
    )


async def internal_exception_handler(request: Request, exc: Exception):
    """Handle any unhandled exception as 500 Internal Server Error."""
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )
