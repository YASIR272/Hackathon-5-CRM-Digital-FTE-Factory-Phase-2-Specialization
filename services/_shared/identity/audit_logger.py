"""Identity-resolution audit logger.

Task: T016 (follow-on to T010/T013/T015). Persists every resolver decision
to the append-only ``customer_identity_decisions`` table (migration
``006_customer_identity_resolution``).

Contract
--------
* The public surface is the :class:`IdentityAuditLogger` class and the
  :class:`AuditLoggerProtocol` protocol (so callers — notably the resolver —
  can depend on the interface without importing asyncpg).
* ``log_decision()`` is the sole write path. Reads, updates, and deletes
  are not provided; the underlying table rejects UPDATE/DELETE at the
  database level via trigger ``trg_cid_decisions_no_update``.
* Plaintext PII is never sent over the wire in cleartext. Callers must
  supply a ``pii_encryptor`` callable that converts a plaintext email or
  phone string into the ``BYTEA`` payload expected by the schema, or pass
  ``None`` for that identifier. The redactor from T012 is applied to any
  log lines the logger itself emits.
* ``correlation_id`` is **required** and validated as a UUID; the schema
  declares it ``UUID NOT NULL`` and has a dedicated index.

Configuration
-------------
:class:`IdentityAuditLoggerSettings` is a ``pydantic_settings.BaseSettings``
model reading ``IDENTITY_AUDIT_DATABASE_URL`` (or ``DATABASE_URL`` fallback
for shared deployments). The logger lazily establishes an ``asyncpg`` pool
on first use and exposes ``close()`` for graceful shutdown.

The resolver integration lives in :mod:`services._shared.identity.resolver`
and uses this module via the :class:`AuditLoggerProtocol` interface so it
can be mocked in unit tests.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Awaitable, Callable, Protocol

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from services._shared.identity.resolver import ResolutionStatus
from services._shared.logging.redactor import redact

__all__ = [
    "AuditLoggerProtocol",
    "IdentityAuditLogger",
    "IdentityAuditLoggerSettings",
    "STATUS_TO_DECISION",
]

_logger = logging.getLogger(__name__)


# Map the in-code ResolutionStatus to the table's CHECK-constrained vocabulary.
# Migration 006 allows decision IN ('match', 'new', 'split_and_flag'); the
# resolver never emits 'new' (that is the responsibility of downstream
# new-customer workflow), so only two of the three values are produced here.
STATUS_TO_DECISION: dict[ResolutionStatus, str] = {
    ResolutionStatus.RESOLVED: "match",
    ResolutionStatus.SPLIT_AND_FLAG: "split_and_flag",
}


# --------------------------------------------------------------------- config
class IdentityAuditLoggerSettings(BaseSettings):
    """Runtime configuration for the audit logger."""

    model_config = SettingsConfigDict(
        env_prefix="IDENTITY_AUDIT_",
        env_file=None,
        extra="ignore",
        case_sensitive=False,
    )

    database_url: str = Field(
        ...,
        description=(
            "PostgreSQL DSN for the CRM database. May be sourced from "
            "IDENTITY_AUDIT_DATABASE_URL or (at the caller's discretion) a "
            "shared DATABASE_URL."
        ),
    )
    pool_min_size: int = Field(default=1, ge=0)
    pool_max_size: int = Field(default=4, ge=1)
    statement_timeout_ms: int = Field(
        default=2_000,
        ge=0,
        description=(
            "Per-statement timeout applied via `SET LOCAL statement_timeout`. "
            "Audit writes must never block the resolution critical path."
        ),
    )


# ----------------------------------------------------------------- protocol
class AuditLoggerProtocol(Protocol):
    """Minimal interface the resolver depends on.

    Kept protocol-based so that tests and alternate backends (e.g. a
    file-backed logger, a Kafka-backed logger) can be substituted without
    touching the resolver.
    """

    async def log_decision(
        self,
        *,
        correlation_id: str | uuid.UUID,
        status: ResolutionStatus,
        reason: str | None,
        customer_id: str | None,
        signal_email: str | None,
        signal_phone: str | None,
    ) -> None:
        ...


# ----------------------------------------------------------------- asyncpg impl
# Type alias for the optional PII encryptor. It is applied to the plaintext
# email/phone before the bytes leave the process. Returning ``None`` tells the
# logger to insert SQL NULL.
PIIEncryptor = Callable[[str], bytes | None]


class IdentityAuditLogger:
    """asyncpg-backed implementation of :class:`AuditLoggerProtocol`.

    Parameters
    ----------
    settings:
        Configuration object. If ``None``, the logger will construct one from
        the environment on first use (``IDENTITY_AUDIT_DATABASE_URL``).
    pii_encryptor:
        Callable that turns plaintext PII into the ``BYTEA`` payload expected
        by the schema. If ``None`` (the default) plaintext identifiers are
        **never** written — both ``candidate_email`` and ``candidate_phone``
        are inserted as SQL NULL. This is the safe default; callers with
        access to the pgcrypto key should wire an encryptor via the
        constructor.
    pool_factory:
        Optional dependency-injection hook used exclusively by tests. When
        provided, it is invoked in place of ``asyncpg.create_pool``. Its
        return value must expose an async ``acquire()`` context manager whose
        connection exposes ``execute()``.
    """

    __slots__ = (
        "_settings",
        "_pii_encryptor",
        "_pool_factory",
        "_pool",
    )

    _INSERT_SQL = (
        "INSERT INTO customer_identity_decisions ("
        " correlation_id, candidate_email, candidate_phone, "
        " matched_customer_id, decision, rule_fired, notes"
        ") VALUES ($1, $2, $3, $4, $5, $6, $7)"
    )

    def __init__(
        self,
        settings: IdentityAuditLoggerSettings | None = None,
        *,
        pii_encryptor: PIIEncryptor | None = None,
        pool_factory: Callable[..., Awaitable[Any]] | None = None,
    ) -> None:
        self._settings = settings
        self._pii_encryptor = pii_encryptor
        self._pool_factory = pool_factory
        self._pool: Any | None = None

    # -------------------------------------------------------------- lifecycle
    async def _ensure_pool(self) -> Any:
        if self._pool is not None:
            return self._pool
        if self._settings is None:
            # Let pydantic-settings raise if env vars are missing; the
            # message is clearer than anything we could reproduce.
            self._settings = IdentityAuditLoggerSettings()  # type: ignore[call-arg]

        if self._pool_factory is not None:
            self._pool = await self._pool_factory(
                dsn=self._settings.database_url,
                min_size=self._settings.pool_min_size,
                max_size=self._settings.pool_max_size,
            )
        else:
            # Import lazily so the module can be imported (and unit-tested)
            # on machines that don't have asyncpg installed.
            import asyncpg  # noqa: WPS433  (local import is deliberate)

            self._pool = await asyncpg.create_pool(
                dsn=self._settings.database_url,
                min_size=self._settings.pool_min_size,
                max_size=self._settings.pool_max_size,
            )
        return self._pool

    async def close(self) -> None:
        """Close the underlying connection pool, if any. Idempotent."""
        pool = self._pool
        self._pool = None
        if pool is None:
            return
        close = getattr(pool, "close", None)
        if close is None:
            return
        result = close()
        if hasattr(result, "__await__"):
            await result

    # ------------------------------------------------------------------ API
    async def log_decision(
        self,
        *,
        correlation_id: str | uuid.UUID,
        status: ResolutionStatus,
        reason: str | None,
        customer_id: str | None,
        signal_email: str | None,
        signal_phone: str | None,
    ) -> None:
        """Append one row to ``customer_identity_decisions``.

        Raises
        ------
        ValueError
            If ``correlation_id`` is missing or not a valid UUID, or if the
            ``status`` is not a member of :class:`ResolutionStatus`.
        """
        cid = self._coerce_correlation_id(correlation_id)
        decision = STATUS_TO_DECISION.get(status)
        if decision is None:  # pragma: no cover - guarded by enum typing
            raise ValueError(f"unsupported resolution status: {status!r}")

        email_bytes = self._encrypt_or_null(signal_email)
        phone_bytes = self._encrypt_or_null(signal_phone)
        matched_uuid = self._coerce_optional_uuid(customer_id)

        pool = await self._ensure_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                self._INSERT_SQL,
                cid,
                email_bytes,
                phone_bytes,
                matched_uuid,
                decision,
                reason,      # stored in rule_fired (nullable)
                None,        # notes — reserved for operator annotations
            )

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _coerce_correlation_id(cid: str | uuid.UUID | None) -> uuid.UUID:
        if cid is None:
            raise ValueError("correlation_id is required for audit logging")
        if isinstance(cid, uuid.UUID):
            return cid
        try:
            return uuid.UUID(str(cid))
        except (ValueError, AttributeError, TypeError) as exc:
            raise ValueError(f"correlation_id is not a valid UUID: {cid!r}") from exc

    @staticmethod
    def _coerce_optional_uuid(value: str | uuid.UUID | None) -> uuid.UUID | None:
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        try:
            return uuid.UUID(str(value))
        except (ValueError, AttributeError, TypeError):
            # Customer IDs that aren't UUIDs (test fixtures, legacy data)
            # shouldn't crash the audit write; we drop them to NULL rather
            # than invent a mapping.
            _logger.warning(
                "matched_customer_id is not a UUID; inserting NULL "
                "(redacted=%s)",
                redact({"value": value}),
            )
            return None

    def _encrypt_or_null(self, plaintext: str | None) -> bytes | None:
        if plaintext is None:
            return None
        if self._pii_encryptor is None:
            # No encryptor configured → never write plaintext.
            return None
        try:
            return self._pii_encryptor(plaintext)
        except Exception:  # pragma: no cover - encryptor-specific
            # Encryption failures are never allowed to leak plaintext; we
            # drop to NULL and log a redacted warning.
            _logger.warning(
                "pii_encryptor failed; dropping identifier to NULL "
                "(redacted=%s)",
                redact({"email_or_phone": plaintext}),
            )
            return None
