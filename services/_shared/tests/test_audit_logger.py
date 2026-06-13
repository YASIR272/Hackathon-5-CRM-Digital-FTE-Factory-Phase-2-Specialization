"""Unit tests for services/_shared/identity/audit_logger.py (T016).

``pytest-asyncio`` is not installed in this project; each async test body is
driven by ``asyncio.run`` in a thin sync wrapper. This keeps the suite
dependency-free and compatible with the existing pytest configuration.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

from services._shared.identity.audit_logger import (
    STATUS_TO_DECISION,
    IdentityAuditLogger,
    IdentityAuditLoggerSettings,
)
from services._shared.identity.resolver import ResolutionStatus


# --------------------------------------------------------------------- fakes
class FakeConnection:
    """Captures every ``execute`` call for assertion."""

    def __init__(self) -> None:
        self.executed: list[tuple[str, tuple[Any, ...]]] = []

    async def execute(self, sql: str, *args: Any) -> None:
        self.executed.append((sql, args))


class FakePool:
    def __init__(self) -> None:
        self.conn = FakeConnection()
        self.closed = False

    def acquire(self) -> "FakePool":
        return self

    async def __aenter__(self) -> FakeConnection:
        return self.conn

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def close(self) -> None:
        self.closed = True


def _make_logger(
    *,
    pii_encryptor=None,
    pool: FakePool | None = None,
) -> tuple[IdentityAuditLogger, FakePool]:
    pool = pool or FakePool()

    async def factory(**_kwargs: Any) -> FakePool:
        return pool

    settings = IdentityAuditLoggerSettings(
        database_url="postgresql://test/test",
    )
    logger = IdentityAuditLogger(
        settings=settings,
        pii_encryptor=pii_encryptor,
        pool_factory=factory,
    )
    return logger, pool


def _run(coro) -> Any:
    return asyncio.run(coro)


# --------------------------------------------------------------------- tests
def test_status_to_decision_mapping_matches_schema_check() -> None:
    assert STATUS_TO_DECISION[ResolutionStatus.RESOLVED] == "match"
    assert STATUS_TO_DECISION[ResolutionStatus.SPLIT_AND_FLAG] == "split_and_flag"
    assert set(STATUS_TO_DECISION.values()) <= {"match", "new", "split_and_flag"}


def test_log_decision_resolved_inserts_match_row() -> None:
    logger, pool = _make_logger()
    cid = uuid.uuid4()
    customer_id = uuid.uuid4()

    _run(
        logger.log_decision(
            correlation_id=cid,
            status=ResolutionStatus.RESOLVED,
            reason=None,
            customer_id=str(customer_id),
            signal_email="alice@example.com",
            signal_phone=None,
        )
    )

    assert len(pool.conn.executed) == 1
    sql, args = pool.conn.executed[0]
    assert "INSERT INTO customer_identity_decisions" in sql
    (
        correlation,
        email_bytes,
        phone_bytes,
        matched_uuid,
        decision,
        rule_fired,
        notes,
    ) = args
    assert correlation == cid
    assert decision == "match"
    assert matched_uuid == customer_id
    assert rule_fired is None
    # No encryptor configured → plaintext must never be sent.
    assert email_bytes is None
    assert phone_bytes is None
    assert notes is None


def test_log_decision_split_and_flag_writes_reason_code() -> None:
    logger, pool = _make_logger()
    _run(
        logger.log_decision(
            correlation_id=uuid.uuid4(),
            status=ResolutionStatus.SPLIT_AND_FLAG,
            reason="shared_household_phone",
            customer_id=None,
            signal_email=None,
            signal_phone="+15555550100",
        )
    )
    _, args = pool.conn.executed[0]
    assert args[4] == "split_and_flag"
    assert args[5] == "shared_household_phone"
    assert args[3] is None


def test_log_decision_no_identifiers_writes_nulls_for_pii() -> None:
    logger, pool = _make_logger()
    _run(
        logger.log_decision(
            correlation_id=uuid.uuid4(),
            status=ResolutionStatus.SPLIT_AND_FLAG,
            reason="no_identifiers",
            customer_id=None,
            signal_email=None,
            signal_phone=None,
        )
    )
    _, args = pool.conn.executed[0]
    assert args[1] is None
    assert args[2] is None
    assert args[5] == "no_identifiers"


def test_log_decision_redacts_plaintext_when_no_encryptor_present() -> None:
    logger, pool = _make_logger()
    secret_email = "leaky@example.com"
    secret_phone = "+15555559999"

    _run(
        logger.log_decision(
            correlation_id=uuid.uuid4(),
            status=ResolutionStatus.SPLIT_AND_FLAG,
            reason="no_candidate_match",
            customer_id=None,
            signal_email=secret_email,
            signal_phone=secret_phone,
        )
    )
    _, args = pool.conn.executed[0]
    serialised = json.dumps([repr(a) for a in args])
    assert secret_email not in serialised
    assert secret_phone not in serialised


def test_log_decision_uses_pii_encryptor_when_provided() -> None:
    captured: list[str] = []

    def encrypt(plaintext: str) -> bytes:
        captured.append(plaintext)
        return b"ENC:" + plaintext.encode("utf-8")[::-1]

    logger, pool = _make_logger(pii_encryptor=encrypt)
    _run(
        logger.log_decision(
            correlation_id=uuid.uuid4(),
            status=ResolutionStatus.RESOLVED,
            reason=None,
            customer_id=None,
            signal_email="a@b.com",
            signal_phone="+15555550100",
        )
    )
    _, args = pool.conn.executed[0]
    assert args[1] == b"ENC:" + b"a@b.com"[::-1]
    assert args[2] == b"ENC:" + b"+15555550100"[::-1]
    assert captured == ["a@b.com", "+15555550100"]


def test_log_decision_requires_correlation_id() -> None:
    logger, _ = _make_logger()
    with pytest.raises(ValueError, match="correlation_id"):
        _run(
            logger.log_decision(
                correlation_id=None,  # type: ignore[arg-type]
                status=ResolutionStatus.RESOLVED,
                reason=None,
                customer_id=None,
                signal_email=None,
                signal_phone=None,
            )
        )


def test_log_decision_rejects_non_uuid_correlation_id() -> None:
    logger, _ = _make_logger()
    with pytest.raises(ValueError, match="not a valid UUID"):
        _run(
            logger.log_decision(
                correlation_id="not-a-uuid",
                status=ResolutionStatus.RESOLVED,
                reason=None,
                customer_id=None,
                signal_email=None,
                signal_phone=None,
            )
        )


def test_log_decision_accepts_string_uuid() -> None:
    logger, pool = _make_logger()
    cid_str = "11111111-2222-3333-4444-555555555555"
    _run(
        logger.log_decision(
            correlation_id=cid_str,
            status=ResolutionStatus.RESOLVED,
            reason=None,
            customer_id=None,
            signal_email=None,
            signal_phone=None,
        )
    )
    _, args = pool.conn.executed[0]
    assert args[0] == uuid.UUID(cid_str)


def test_log_decision_drops_non_uuid_customer_id_to_null() -> None:
    logger, pool = _make_logger()
    _run(
        logger.log_decision(
            correlation_id=uuid.uuid4(),
            status=ResolutionStatus.RESOLVED,
            reason=None,
            customer_id="legacy-string-id",
            signal_email=None,
            signal_phone=None,
        )
    )
    _, args = pool.conn.executed[0]
    assert args[3] is None


def test_close_is_idempotent() -> None:
    logger, pool = _make_logger()
    _run(
        logger.log_decision(
            correlation_id=uuid.uuid4(),
            status=ResolutionStatus.RESOLVED,
            reason=None,
            customer_id=None,
            signal_email=None,
            signal_phone=None,
        )
    )
    _run(logger.close())
    assert pool.closed is True
    _run(logger.close())
