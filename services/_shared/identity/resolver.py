"""Deterministic customer identity resolution.

Task: T013 (Sub-Phase 1 — Foundation Hardening).

Rules (in priority order)
-------------------------
1. **Verified email match** — if the inbound signal carries an email that
   matches *exactly one* existing customer's verified email, that customer
   is the resolved identity.
2. **Phone fallback** — if no email match is found, match on normalised phone
   number (E.164). If exactly one customer owns that phone, resolve to them.
3. **Multiple verified emails per customer** — supported; we pick the match
   deterministically by comparing against the customer's *entire* verified-email
   set.

Ambiguity contract
------------------
The resolver is **conservative**: whenever the inputs could plausibly refer to
more than one existing customer, it returns ``status="split_and_flag"`` with a
machine-readable ``reason`` and the list of candidate customer IDs. It never
silently merges.

Split-and-flag triggers:
* Shared-household phone (same phone owned by ≥ 2 customers) with no
  disambiguating email.
* Typo / near-duplicate email — the signal's email is within Damerau-Levenshtein
  distance ≤ 2 of an existing customer's verified email but is not an exact
  match. (The caller is expected to surface the near-match to a human.)
* The signal's email matches customer A while the signal's phone matches
  customer B (cross-identifier conflict).
* Either identifier matches ≥ 2 customers.

Missing inputs:
* Signal with neither email nor phone → ``status="split_and_flag"``,
  ``reason="no_identifiers"``. Callers must create a brand-new customer via a
  separate workflow; the resolver refuses to guess.

Determinism
-----------
For any given ``(signal, candidates)`` pair the output is byte-identical across
invocations. Candidate lists are sorted before comparison and reason codes are
fixed strings.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Iterable, Sequence

if TYPE_CHECKING:
    import uuid as _uuid

    from services._shared.identity.audit_logger import AuditLoggerProtocol

_audit_logger_error = logging.getLogger(__name__ + ".audit")

__all__ = [
    "IdentityCandidate",
    "IdentityResolver",
    "ResolutionResult",
    "ResolutionStatus",
    "resolve",
    "resolve_with_audit",
]


# --------------------------------------------------------------------- types
class ResolutionStatus(str, Enum):
    """Explicit outcome of a resolution attempt."""

    RESOLVED = "resolved"
    SPLIT_AND_FLAG = "split_and_flag"


@dataclass(frozen=True)
class IdentityCandidate:
    """An existing customer record that could be a match for a signal.

    ``emails`` is the set of *verified* emails owned by the customer. The
    resolver does not consider unverified emails.
    """

    customer_id: str
    emails: frozenset[str] = field(default_factory=frozenset)
    phone: str | None = None


@dataclass(frozen=True)
class ResolutionResult:
    status: ResolutionStatus
    customer_id: str | None = None
    reason: str | None = None
    candidates: tuple[str, ...] = ()

    @property
    def is_resolved(self) -> bool:
        return self.status is ResolutionStatus.RESOLVED


# --------------------------------------------------------------------- impl
_EMAIL_NORMALISE_RE = re.compile(r"\s+")
_PHONE_STRIP_RE = re.compile(r"[^\d+]")


def _normalise_email(email: str | None) -> str | None:
    if email is None:
        return None
    cleaned = _EMAIL_NORMALISE_RE.sub("", email).strip().lower()
    return cleaned or None


def _normalise_phone(phone: str | None) -> str | None:
    """Reduce a phone number to digits (and optional leading +).

    Not a full E.164 validator — the resolver trusts upstream normalisation
    and only defends against whitespace / punctuation differences.
    """
    if phone is None:
        return None
    cleaned = _PHONE_STRIP_RE.sub("", phone)
    return cleaned or None


def _damerau_levenshtein(a: str, b: str, *, max_distance: int) -> int:
    """Damerau-Levenshtein distance with an early-exit bound.

    Returns ``max_distance + 1`` as soon as the running minimum exceeds the
    bound; callers only care about "close enough" vs "not close".
    """
    if a == b:
        return 0
    if abs(len(a) - len(b)) > max_distance:
        return max_distance + 1

    # Three-row DP for Damerau-Levenshtein (needs row i-2 for transpositions).
    # O(len(a) * len(b)) time, O(len(b)) space.
    n, m = len(a), len(b)
    prev_prev: list[int] = [0] * (m + 1)
    prev: list[int] = list(range(m + 1))
    for i in range(1, n + 1):
        curr = [i] + [0] * m
        row_min = curr[0]
        ca = a[i - 1]
        for j in range(1, m + 1):
            cb = b[j - 1]
            cost = 0 if ca == cb else 1
            curr[j] = min(
                curr[j - 1] + 1,          # insertion
                prev[j] + 1,              # deletion
                prev[j - 1] + cost,       # substitution
            )
            # Transposition (Damerau extension): swap of adjacent chars.
            if (
                i > 1
                and j > 1
                and a[i - 1] == b[j - 2]
                and a[i - 2] == b[j - 1]
            ):
                curr[j] = min(curr[j], prev_prev[j - 2] + cost)
            if curr[j] < row_min:
                row_min = curr[j]
        if row_min > max_distance:
            return max_distance + 1
        prev_prev = prev
        prev = curr
    return prev[-1]


class IdentityResolver:
    """Resolve an inbound signal to at most one existing customer.

    Parameters
    ----------
    typo_distance:
        Maximum Damerau-Levenshtein distance at which two email addresses are
        considered "suspiciously similar" and trigger ``split_and_flag``.
        Default is 2 — enough to catch single-character typos and common
        transpositions without false-positiving on distinct addresses.
    """

    __slots__ = ("_typo_distance",)

    def __init__(self, typo_distance: int = 2) -> None:
        if typo_distance < 0:
            raise ValueError("typo_distance must be >= 0")
        self._typo_distance = typo_distance

    # ------------------------------------------------------------------ API
    def resolve(
        self,
        *,
        signal_email: str | None,
        signal_phone: str | None,
        candidates: Sequence[IdentityCandidate] | Iterable[IdentityCandidate],
    ) -> ResolutionResult:
        email = _normalise_email(signal_email)
        phone = _normalise_phone(signal_phone)

        if email is None and phone is None:
            return ResolutionResult(
                status=ResolutionStatus.SPLIT_AND_FLAG,
                reason="no_identifiers",
            )

        candidate_list = list(candidates)

        email_matches: list[str] = []
        phone_matches: list[str] = []
        typo_suspects: list[str] = []

        for cand in candidate_list:
            cand_emails = {_normalise_email(e) or "" for e in cand.emails}
            cand_emails.discard("")
            cand_phone = _normalise_phone(cand.phone)

            if email is not None and email in cand_emails:
                email_matches.append(cand.customer_id)
            elif email is not None and cand_emails:
                # Check for near-duplicate email (typo) — only if no exact match
                # was possible for this candidate.
                for ce in cand_emails:
                    if _damerau_levenshtein(
                        email, ce, max_distance=self._typo_distance
                    ) <= self._typo_distance:
                        typo_suspects.append(cand.customer_id)
                        break

            if phone is not None and cand_phone is not None and cand_phone == phone:
                phone_matches.append(cand.customer_id)

        email_matches_sorted = sorted(set(email_matches))
        phone_matches_sorted = sorted(set(phone_matches))
        typo_suspects_sorted = sorted(set(typo_suspects) - set(email_matches_sorted))

        # --- Rule 1: verified email is authoritative when unambiguous ------
        if len(email_matches_sorted) == 1:
            resolved_id = email_matches_sorted[0]
            # Cross-identifier conflict: email says A, phone says B.
            if phone_matches_sorted and resolved_id not in phone_matches_sorted:
                return ResolutionResult(
                    status=ResolutionStatus.SPLIT_AND_FLAG,
                    reason="email_phone_conflict",
                    candidates=tuple(
                        sorted(set(email_matches_sorted + phone_matches_sorted))
                    ),
                )
            return ResolutionResult(
                status=ResolutionStatus.RESOLVED,
                customer_id=resolved_id,
            )

        if len(email_matches_sorted) > 1:
            return ResolutionResult(
                status=ResolutionStatus.SPLIT_AND_FLAG,
                reason="multiple_email_matches",
                candidates=tuple(email_matches_sorted),
            )

        # --- Typo check: email provided but no exact match, near-miss found -
        # We flag rather than merge, so a human can confirm.
        if email is not None and typo_suspects_sorted:
            return ResolutionResult(
                status=ResolutionStatus.SPLIT_AND_FLAG,
                reason="email_typo_near_match",
                candidates=tuple(typo_suspects_sorted),
            )

        # --- Rule 2: phone fallback -----------------------------------------
        if len(phone_matches_sorted) == 1:
            return ResolutionResult(
                status=ResolutionStatus.RESOLVED,
                customer_id=phone_matches_sorted[0],
            )

        if len(phone_matches_sorted) > 1:
            # Shared-household phone — conservative split.
            return ResolutionResult(
                status=ResolutionStatus.SPLIT_AND_FLAG,
                reason="shared_household_phone",
                candidates=tuple(phone_matches_sorted),
            )

        # --- No match at all ------------------------------------------------
        return ResolutionResult(
            status=ResolutionStatus.SPLIT_AND_FLAG,
            reason="no_candidate_match",
        )


    # ------------------------------------------------ audit-integrated entry
    async def resolve_with_audit(
        self,
        *,
        correlation_id: "str | _uuid.UUID",
        signal_email: str | None,
        signal_phone: str | None,
        candidates: Sequence[IdentityCandidate] | Iterable[IdentityCandidate],
        audit_logger: "AuditLoggerProtocol | None",
    ) -> ResolutionResult:
        """Resolve the signal and persist the decision to the audit log.

        The resolution outcome is computed first (fully deterministic, no I/O).
        If ``audit_logger`` is not None, ``log_decision`` is awaited afterwards;
        any exception from the audit write is caught and emitted as a warning —
        the resolver never surfaces an audit-write failure to the caller,
        because that would couple the channel's availability to the audit
        subsystem's availability, which we explicitly decided against.

        The ``correlation_id`` argument is required (matches the audit table's
        ``UUID NOT NULL``); it is accepted here rather than at the DB layer so
        callers are forced to thread it through from the inbound message.
        """
        result = self.resolve(
            signal_email=signal_email,
            signal_phone=signal_phone,
            candidates=candidates,
        )
        if audit_logger is not None:
            try:
                await audit_logger.log_decision(
                    correlation_id=correlation_id,
                    status=result.status,
                    reason=result.reason,
                    customer_id=result.customer_id,
                    signal_email=signal_email,
                    signal_phone=signal_phone,
                )
            except Exception as exc:  # noqa: BLE001 — audit must never break resolution
                _audit_logger_error.warning(
                    "identity audit log_decision failed; resolution result preserved "
                    "(correlation_id=%s, status=%s, reason=%s): %s",
                    correlation_id,
                    result.status.value,
                    result.reason,
                    exc,
                )
        return result


_DEFAULT = IdentityResolver()


def resolve(
    *,
    signal_email: str | None,
    signal_phone: str | None,
    candidates: Sequence[IdentityCandidate] | Iterable[IdentityCandidate],
) -> ResolutionResult:
    """Module-level convenience wrapper using the default resolver."""
    return _DEFAULT.resolve(
        signal_email=signal_email,
        signal_phone=signal_phone,
        candidates=candidates,
    )


async def resolve_with_audit(
    *,
    correlation_id: "str | _uuid.UUID",
    signal_email: str | None,
    signal_phone: str | None,
    candidates: Sequence[IdentityCandidate] | Iterable[IdentityCandidate],
    audit_logger: "AuditLoggerProtocol | None",
) -> ResolutionResult:
    """Module-level convenience wrapper for :meth:`IdentityResolver.resolve_with_audit`."""
    return await _DEFAULT.resolve_with_audit(
        correlation_id=correlation_id,
        signal_email=signal_email,
        signal_phone=signal_phone,
        candidates=candidates,
        audit_logger=audit_logger,
    )
