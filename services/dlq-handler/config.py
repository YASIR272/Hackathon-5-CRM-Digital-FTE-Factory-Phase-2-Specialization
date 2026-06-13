"""DLQ handler service configuration.

Loads Kafka consumer settings from environment variables via pydantic-settings.
Matches the convention used by ``services/api/config.py``. Production values are
injected via ExternalSecret (tasks.md T021); the defaults here are safe for
docker-compose local development only.
"""

from __future__ import annotations

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DLQHandlerSettings(BaseSettings):
    """Environment-driven configuration for the DLQ handler service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    kafka_bootstrap_servers: str = Field(
        default="kafka:9092",
        description="Comma-separated Kafka broker list.",
    )
    kafka_group_id: str = Field(
        default="dlq-handler",
        description="Kafka consumer group ID for the DLQ handler.",
    )
    dlq_topics: list[str] = Field(
        default_factory=lambda: [
            "inbound.webform.dlq",
            "inbound.gmail.dlq",
            "inbound.whatsapp.dlq",
            "tickets.created.dlq",
        ],
        description="Dead-letter topics to consume from.",
    )

    @field_validator("dlq_topics", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Accept a comma-separated string from env (e.g. ``DLQ_TOPICS=a,b,c``)."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


settings = DLQHandlerSettings()
