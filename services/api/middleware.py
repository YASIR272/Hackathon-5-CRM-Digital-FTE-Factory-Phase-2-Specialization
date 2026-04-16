"""Minimal request logging middleware."""

from fastapi import Request


async def request_logging_middleware(request: Request, call_next):
    """Log incoming requests. Placeholder only."""
    # TODO: implement real logging later
    response = await call_next(request)
    return response
