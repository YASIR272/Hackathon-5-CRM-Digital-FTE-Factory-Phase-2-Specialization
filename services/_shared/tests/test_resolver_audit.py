"""Tests for IdentityResolver.resolve_with_audit (T017).

Uses plain ``asyncio.run`` wrappers because pytest-asyncio is not installed.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

import pytest

from services._shared.identity.audit_logger import AuditLoggerProtocol
from services._shared.identity.resolver import (
    IdentityCandidate,
    IdentityResolver,
    ResolutionStatus,
    resolve_with_audit,
)


class RecordingLogger:
    """In-memory AuditLoggerProtocol implementation for tests."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def log_decision(
        self,
        *,
        correlation_id: Any,
        status: ResolutionStatus,
        reason: str | None,
        customer_id: str | None,
        signal_email: str | None,
        signal_phone: str | None,
    ) -> None:
        self.calls.append(
            dict(
                correlation_id=correlation_id,
                status=status,
                reason=reason,
                customer_id=customer_id,
                signal_email=signal_email,
                signal_phone=signal_phone,
            )
        )


class ExplodingLogger:
    async def log_decision(self, **_kwargs: Any) -> None:
        raise RuntimeError("audit backend unavailable")


def _cand(cid: str, *emails: str, phone: str | None = None) -> IdentityCandidate:
    return IdentityCandidate(cid, emails=frozenset(emails), phone=phone)


def _run(coro):
    return asyncio.run(coro)


def test_audit_logger_conforms_to_protocol() -> None:
    rec: AuditLoggerProtocol = RecordingLogger()  # noqa: F841


def test_resolve_with_audit_logs_resolved_case() -> None:
    resolver = IdentityResolver()
    audit = RecordingLogger()
    cid = uuid.uuid4()
    result = _run(
        resolver.resolve_with_audit(
            correlation_id=cid,
            signal_email="alice@example.com",
            signal_phone=None,
            candidates=[_cand("c1", "alice@example.com")],
            audit_logger=audit,
        )
    )
    assert result.status is ResolutionStatus.RESOLVED
    assert result.customer_id == "c1"
    assert len(audit.calls) == 1
    call = audit.calls[0]
    assert call["correlation_id"] == cid
    assert call["status"] is ResolutionStatus.RESOLVED
    assert call["reason"] is None
    assert call["customer_id"] == "c1"


def test_resolve_with_audit_logs_split_and_flag_reason() -> None:
    resolver = IdentityResolver()
    audit = RecordingLogger()
    cid = uuid.uuid4()
    result = _run(
        resolver.resolve_with_audit(
            correlation_id=cid,
            signal_email=None,
            signal_phone="+15555550100",
            candidates=[
                _cand("c1", phone="+15555550100"),
                _cand("c2", phone="+15555550100"),
            ],
            audit_logger=audit,
        )
    )
    assert result.status is ResolutionStatus.SPLIT_AND_FLAG
    assert result.reason == "shared_household_phone"
    assert audit.calls[0]["reason"] == "shared_household_phone"
    assert audit.calls[0]["customer_id"] is None


def test_resolve_with_audit_logs_no_identifiers() -> None:
    audit = RecordingLogger()
    cid = uuid.uuid4()
    result = _run(
        resolve_with_audit(
            correlation_id=cid,
            signal_email=None,
            signal_phone=None,
            candidates=[_cand("c1", "a@b.com")],
            audit_logger=audit,
        )
    )
    assert result.reason == "no_identifiers"
    assert audit.calls[0]["reason"] == "no_identifiers"
    assert audit.calls[0]["signal_email"] is None
    assert audit.calls[0]["signal_phone"] is None


def test_audit_logger_failure_does_not_break_resolution(
    caplog: pytest.LogCaptureFixture,
) -> None:
    resolver = IdentityResolver()
    audit = ExplodingLogger()
    cid = uuid.uuid4()
    with caplog.at_level(
        logging.WARNING, logger="services._shared.identity.resolver.audit"
    ):
        result = _run(
            resolver.resolve_with_audit(
                correlation_id=cid,
                signal_email="alice@example.com",
                signal_phone=None,
                candidates=[_cand("c1", "alice@example.com")],
                audit_logger=audit,
            )
        )
    assert result.status is ResolutionStatus.RESOLVED
    assert result.customer_id == "c1"
    assert any(
        "identity audit log_decision failed" in rec.message for rec in caplog.records
    )


def test_resolve_with_audit_none_logger_is_noop() -> None:
    resolver = IdentityResolver()
    result = _run(
        resolver.resolve_with_audit(
            correlation_id=uuid.uuid4(),
            signal_email="alice@example.com",
            signal_phone=None,
            candidates=[_cand("c1", "alice@example.com")],
            audit_logger=None,
        )
    )
    assert result.status is ResolutionStatus.RESOLVED


def test_resolve_with_audit_is_deterministic() -> None:
    resolver = IdentityResolver()
    cands = [
        _cand("c2", "alice@example.com"),
        _cand("c1", phone="+15555550100"),
    ]
    cid = uuid.uuid4()
    triples = []
    for _ in range(5):
        audit = RecordingLogger()
        r = _run(
            resolver.resolve_with_audit(
                correlation_id=cid,
                signal_email="alice@example.com",
                signal_phone="+15555550100",
                candidates=cands,
                audit_logger=audit,
            )
        )
        triples.append(
            (r, audit.calls[0]["status"], audit.calls[0]["reason"])
        )
    assert all(t == triples[0] for t in triples)
