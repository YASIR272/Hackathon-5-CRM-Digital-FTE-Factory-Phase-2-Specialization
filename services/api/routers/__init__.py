"""API routers package."""

from .health import router as health_router
from .customers import router as customers_router
from .tickets import router as tickets_router
from .users import router as users_router
from .webform import router as webform_router

__all__ = [
    "health_router",
    "customers_router",
    "tickets_router",
    "users_router",
    "webform_router",
]
