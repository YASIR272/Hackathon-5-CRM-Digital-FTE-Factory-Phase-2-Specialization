"""Shared identity-resolution helpers for Phase 3 services."""

from services._shared.identity.audit_logger import (
    AuditLoggerProtocol,
    IdentityAuditLogger,
    IdentityAuditLoggerSettings,
    STATUS_TO_DECISION,
)
from services._shared.identity.resolver import (
    IdentityCandidate,
    IdentityResolver,
    ResolutionResult,
    ResolutionStatus,
    resolve,
    resolve_with_audit,
)

__all__ = [
    "AuditLoggerProtocol",
    "IdentityAuditLogger",
    "IdentityAuditLoggerSettings",
    "IdentityCandidate",
    "IdentityResolver",
    "ResolutionResult",
    "ResolutionStatus",
    "STATUS_TO_DECISION",
    "resolve",
    "resolve_with_audit",
]
