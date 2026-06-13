"""Application configuration loaded from environment variables."""

from typing import Optional

from pydantic import ConfigDict, model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env")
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

    # ---- PII at-rest encryption (Constitution §V / FR-019) -----------------
    # When BOTH keys are present the customer write path encrypts email/phone/
    # name via pgcrypto and dedups on the deterministic email_fingerprint
    # (migration 007). When EITHER is absent the API falls back to the legacy
    # plaintext columns + UNIQUE(email) contract so local dev that has not
    # applied migration 007 keeps working. Mirrors the env contract of the
    # T011 backfill job: PII_ENCRYPTION_KEY (alias PII_MASTER_KEY) + PII_FP_KEY.
    pii_encryption_key: Optional[str] = None
    pii_master_key: Optional[str] = None  # backward-compatible alias
    pii_fp_key: Optional[str] = None

    @model_validator(mode="after")
    def _resolve_pii_encryption_key(self) -> "Settings":
        # Fold the PII_MASTER_KEY alias into the canonical field so the rest of
        # the app only ever reads `pii_encryption_key`.
        if not self.pii_encryption_key and self.pii_master_key:
            object.__setattr__(self, "pii_encryption_key", self.pii_master_key)
        return self

    @property
    def pii_enabled(self) -> bool:
        """True only when both the encryption key and fingerprint key are set."""
        return bool(self.pii_encryption_key) and bool(self.pii_fp_key)


settings = Settings()
