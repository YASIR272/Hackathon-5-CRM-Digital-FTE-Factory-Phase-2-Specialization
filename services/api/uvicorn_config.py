"""Uvicorn server configuration."""

from config import settings

uvicorn_options = {
    "app": "main:app",
    "host": "0.0.0.0",
    "port": 8000,
    "reload": settings.debug,
    "log_level": "debug" if settings.debug else "info",
}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(**uvicorn_options)
