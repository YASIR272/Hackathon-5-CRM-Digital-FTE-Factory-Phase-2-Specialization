"""Tests for services/_shared/identity/resolver.py (T013).

Acceptance: ≥ 20 unit tests covering the rule set and all split-and-flag edges.
"""

from __future__ import annotations

import pytest

from services._shared.identity.resolver import (
    IdentityCandidate,
    IdentityResolver,
    ResolutionResult,
    ResolutionStatus,
    resolve,
)


# --------------------------------------------------------------------- fixtures
def _cand(
    cid: str,
    *emails: str,
    phone: str | None = None,
) -> IdentityCandidate:
    return IdentityCandidate(
        customer_id=cid,
        emails=frozenset(emails),
        phone=phone,
    )


# --------------------------------------------------------------------- happy paths
def test_resolved_by_exact_email() -> None:
    cands = [_cand("c1", "alice@example.com"), _cand("c2", "bob@example.com")]
    r = resolve(signal_email="alice@example.com", signal_phone=None, candidates=cands)
    assert r.status is ResolutionStatus.RESOLVED
    assert r.customer_id == "c1"


def test_email_match_is_case_insensitive() -> None:
    cands = [_cand("c1", "alice@example.com")]
    r = resolve(signal_email="Alice@Example.COM", signal_phone=None, candidates=cands)
    assert r.is_resolved and r.customer_id == "c1"


def test_email_match_ignores_whitespace() -> None:
    cands = [_cand("c1", "alice@example.com")]
    r = resolve(signal_email="  alice@example.com  ", signal_phone=None, candidates=cands)
    assert r.is_resolved and r.customer_id == "c1"


def test_resolved_by_phone_when_no_email_given() -> None:
    cands = [_cand("c1", phone="+15555550100"), _cand("c2", phone="+15555550200")]
    r = resolve(signal_email=None, signal_phone="+15555550100", candidates=cands)
    assert r.is_resolved and r.customer_id == "c1"


def test_phone_normalisation_handles_punctuation() -> None:
    # Signal uses parens+spaces+dashes; candidate uses spaces. After stripping
    # non-digit punctuation both reduce to the same digit string.
    cands = [_cand("c1", phone="+1 555 555 0100")]
    r = resolve(signal_email=None, signal_phone="+1 (555) 555-0100", candidates=cands)
    assert r.is_resolved and r.customer_id == "c1"


def test_customer_with_multiple_verified_emails_matches_any() -> None:
    cands = [_cand("c1", "alice@example.com", "alice.work@corp.io")]
    for signal in ("alice@example.com", "alice.work@corp.io"):
        r = resolve(signal_email=signal, signal_phone=None, candidates=cands)
        assert r.is_resolved and r.customer_id == "c1"


def test_email_wins_over_phone_when_both_match_same_customer() -> None:
    cands = [_cand("c1", "alice@example.com", phone="+15555550100")]
    r = resolve(
        signal_email="alice@example.com",
        signal_phone="+15555550100",
        candidates=cands,
    )
    assert r.is_resolved and r.customer_id == "c1"


# --------------------------------------------------------------------- split_and_flag
def test_no_identifiers_returns_split_and_flag() -> None:
    r = resolve(signal_email=None, signal_phone=None, candidates=[_cand("c1", "a@b.com")])
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "no_identifiers"
    assert r.customer_id is None


def test_no_candidate_match_returns_split_and_flag() -> None:
    r = resolve(
        signal_email="unknown@example.com",
        signal_phone=None,
        candidates=[_cand("c1", "alice@example.com")],
    )
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "no_candidate_match"


def test_shared_household_phone_splits_and_flags() -> None:
    cands = [
        _cand("c1", phone="+15555550100"),
        _cand("c2", phone="+15555550100"),
    ]
    r = resolve(signal_email=None, signal_phone="+15555550100", candidates=cands)
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "shared_household_phone"
    assert r.candidates == ("c1", "c2")


def test_multiple_email_matches_split() -> None:
    # Two customers both have the same verified email (data anomaly) — never merge.
    cands = [
        _cand("c1", "alice@example.com"),
        _cand("c2", "alice@example.com"),
    ]
    r = resolve(signal_email="alice@example.com", signal_phone=None, candidates=cands)
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "multiple_email_matches"
    assert r.candidates == ("c1", "c2")


def test_email_typo_near_match_flags_not_merges() -> None:
    # One-character typo: should be flagged, not resolved.
    cands = [_cand("c1", "alice@example.com")]
    r = resolve(signal_email="alicce@example.com", signal_phone=None, candidates=cands)
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "email_typo_near_match"
    assert r.candidates == ("c1",)


def test_email_transposition_is_typo_not_match() -> None:
    cands = [_cand("c1", "alice@example.com")]
    r = resolve(signal_email="alcie@example.com", signal_phone=None, candidates=cands)
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "email_typo_near_match"


def test_distinct_emails_do_not_trigger_typo_flag() -> None:
    cands = [_cand("c1", "alice@example.com")]
    r = resolve(signal_email="bob@different.io", signal_phone=None, candidates=cands)
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "no_candidate_match"


def test_email_phone_conflict_splits() -> None:
    # Email matches c1, phone matches c2 — refuse to merge.
    cands = [
        _cand("c1", "alice@example.com", phone="+15555550100"),
        _cand("c2", phone="+15555550200"),
    ]
    r = resolve(
        signal_email="alice@example.com",
        signal_phone="+15555550200",
        candidates=cands,
    )
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "email_phone_conflict"
    assert set(r.candidates) == {"c1", "c2"}


def test_missing_phone_on_signal_does_not_flag_when_email_matches() -> None:
    cands = [_cand("c1", "alice@example.com", phone="+15555550100")]
    r = resolve(signal_email="alice@example.com", signal_phone=None, candidates=cands)
    assert r.is_resolved and r.customer_id == "c1"


def test_missing_email_on_signal_falls_back_to_phone() -> None:
    cands = [_cand("c1", "alice@example.com", phone="+15555550100")]
    r = resolve(signal_email=None, signal_phone="+15555550100", candidates=cands)
    assert r.is_resolved and r.customer_id == "c1"


# --------------------------------------------------------------------- edge cases
def test_empty_candidate_list_with_identifiers_flags_no_match() -> None:
    r = resolve(signal_email="a@b.com", signal_phone=None, candidates=[])
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "no_candidate_match"


def test_candidate_with_empty_identifier_set_is_ignored() -> None:
    cands = [_cand("c1"), _cand("c2", "alice@example.com")]
    r = resolve(signal_email="alice@example.com", signal_phone=None, candidates=cands)
    assert r.is_resolved and r.customer_id == "c2"


def test_typo_distance_zero_disables_fuzzy_flag() -> None:
    resolver = IdentityResolver(typo_distance=0)
    cands = [_cand("c1", "alice@example.com")]
    r = resolver.resolve(
        signal_email="alicce@example.com",
        signal_phone=None,
        candidates=cands,
    )
    # With distance=0 no typo flag triggers; signal is just a miss.
    assert r.status is ResolutionStatus.SPLIT_AND_FLAG
    assert r.reason == "no_candidate_match"


def test_typo_distance_negative_rejected() -> None:
    with pytest.raises(ValueError):
        IdentityResolver(typo_distance=-1)


def test_determinism_repeat_invocations_identical() -> None:
    cands = [
        _cand("c2", "alice@example.com"),
        _cand("c1", phone="+15555550100"),
    ]
    results = [
        resolve(signal_email="alice@example.com", signal_phone="+15555550100", candidates=cands)
        for _ in range(5)
    ]
    assert all(r == results[0] for r in results)


def test_candidate_order_does_not_affect_result() -> None:
    a = _cand("c1", phone="+15555550100")
    b = _cand("c2", phone="+15555550100")
    r1 = resolve(signal_email=None, signal_phone="+15555550100", candidates=[a, b])
    r2 = resolve(signal_email=None, signal_phone="+15555550100", candidates=[b, a])
    assert r1 == r2
    assert r1.candidates == ("c1", "c2")


def test_result_is_frozen_dataclass() -> None:
    r = ResolutionResult(status=ResolutionStatus.RESOLVED, customer_id="c1")
    with pytest.raises(Exception):  # FrozenInstanceError
        r.customer_id = "c2"  # type: ignore[misc]


def test_status_string_values() -> None:
    # Downstream code (audit log) relies on these literal values.
    assert ResolutionStatus.RESOLVED.value == "resolved"
    assert ResolutionStatus.SPLIT_AND_FLAG.value == "split_and_flag"
