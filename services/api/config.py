"""Application configuration loaded from environment variables."""

from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Basic application settings."""

    app_name: str = "CRM Digital FTE Factory API"
    app_version: str = "0.1.0"
    debug: bool = False

    # When DATABASE_URL is set (k8s deployments, staging, prod) it takes
    # precedence and the discrete postgres_* fields below are ignored. The
    # discrete fields remain the local-dev default for bare `uvicorn` runs.
    database_url: Optional[str] = None

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "crm_phase2"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"

    kafka_bootstrap_servers: str = "localhost:9092"

    class Config:
        env_file = ".env"


settings = Settings()
