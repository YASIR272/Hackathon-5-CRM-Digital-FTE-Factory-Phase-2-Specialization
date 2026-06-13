"""Tests for services/_shared/logging/redactor.py (T012).

The suite generates ≥ 100 synthetic PII samples and asserts zero leakage
alongside targeted edge-case coverage.
"""

from __future__ import annotations

import json
import random
import string

import pytest

from services._shared.logging.redactor import (
    REDACTED,
    SENSITIVE_FIELDS,
    PIIRedactor,
    redact,
)


# --------------------------------------------------------------------- helpers
def _rand_email(rng: random.Random) -> str:
    user = "".join(rng.choices(string.ascii_lowercase, k=rng.randint(4, 10)))
    domain = rng.choice(["example.com", "mail.test", "corp.io"])
    return f"{user}@{domain}"


def _rand_phone(rng: random.Random) -> str:
    return "+1" + "".join(rng.choices(string.digits, k=10))


def _rand_name(rng: random.Random) -> str:
    first = "".join(rng.choices(string.ascii_letters, k=rng.randint(3, 8))).capitalize()
    last = "".join(rng.choices(string.ascii_letters, k=rng.randint(3, 8))).capitalize()
    return f"{first} {last}"


def _rand_ssn(rng: random.Random) -> str:
    return "-".join(
        [
            "".join(rng.choices(string.digits, k=3)),
            "".join(rng.choices(string.digits, k=2)),
            "".join(rng.choices(string.digits, k=4)),
        ]
    )


def _rand_cc(rng: random.Random) -> str:
    return " ".join(
        "".join(rng.choices(string.digits, k=4)) for _ in range(4)
    )


def _generate_samples(n: int, seed: int = 0xC0FFEE) -> list[tuple[dict, list[str]]]:
    """Return ``n`` (payload, secrets) pairs covering the PII taxonomy."""
    rng = random.Random(seed)
    key_variants = {
        "email": ["email", "user_email", "customerEmail", "EMAIL_ADDRESS", "primary-email"],
        "phone": ["phone", "customerPhone", "PHONE_NUMBER", "mobile_phone", "home-phone"],
        "name": ["name", "full_name", "customerName", "FIRST_NAME", "display-name"],
        # Variants must include the "ssn" token as a substring — the default
        # redactor matches by substring, not by synonym. Callers who want to
        # redact "social_security_number" should configure a custom token set.
        "ssn": ["ssn", "SSN", "ssn_last4", "customer_ssn", "ssn-value"],
        # Variants must include the "credit_card" token (case/punct-insensitive)
        # as a substring. Short aliases like "CC" are intentionally excluded.
        "credit_card": [
            "credit_card",
            "creditCardNumber",
            "credit_card_last4",
            "primary-credit-card",
        ],
    }
    generators = {
        "email": _rand_email,
        "phone": _rand_phone,
        "name": _rand_name,
        "ssn": _rand_ssn,
        "credit_card": _rand_cc,
    }

    samples: list[tuple[dict, list[str]]] = []
    for i in range(n):
        secrets: list[str] = []
        # Pick 1-4 PII fields per sample, randomly nested.
        chosen = rng.sample(list(key_variants), k=rng.randint(1, 4))
        payload: dict = {"sample_index": i, "correlation_id": f"cid-{i:04d}"}
        bucket: dict = payload

        # 40% chance to wrap in a nested dict
        if rng.random() < 0.4:
            payload["meta"] = {"nested": {}}
            bucket = payload["meta"]["nested"]

        for field in chosen:
            key = rng.choice(key_variants[field])
            value = generators[field](rng)
            secrets.append(value)

            # 30% chance the value lives inside a list of dicts.
            if rng.random() < 0.3:
                bucket.setdefault("records", []).append({key: value})
            else:
                bucket[key] = value

        samples.append((payload, secrets))
    return samples


# --------------------------------------------------------------------- config
def test_default_sensitive_fields_match_taxonomy() -> None:
    assert SENSITIVE_FIELDS == frozenset(
        {"email", "phone", "name", "ssn", "credit_card"}
    )


def test_redacted_constant_value() -> None:
    assert REDACTED == "***REDACTED***"


# --------------------------------------------------------------------- basic dict
def test_top_level_dict_redaction() -> None:
    payload = {"email": "a@b.com", "phone": "+15555550100", "greeting": "hi"}
    out = redact(payload)
    assert out == {"email": REDACTED, "phone": REDACTED, "greeting": "hi"}


def test_case_insensitive_matching() -> None:
    payload = {"EMAIL": "x@y.com", "Phone": "123", "FULL_NAME": "J D", "ok": True}
    out = redact(payload)
    assert out["EMAIL"] == REDACTED
    assert out["Phone"] == REDACTED
    assert out["FULL_NAME"] == REDACTED
    assert out["ok"] is True


def test_partial_key_match() -> None:
    payload = {
        "user_email": "a@b.com",
        "customerPhone": "123",
        "credit_card_last4": "4242",
        "customer_id": "keep-me",
    }
    out = redact(payload)
    assert out["user_email"] == REDACTED
    assert out["customerPhone"] == REDACTED
    assert out["credit_card_last4"] == REDACTED
    assert out["customer_id"] == "keep-me"


def test_non_pii_keys_untouched() -> None:
    payload = {"id": 42, "status": "active", "tags": ["a", "b"]}
    assert redact(payload) == payload


# --------------------------------------------------------------------- nesting
def test_nested_dict_redaction() -> None:
    payload = {"outer": {"inner": {"email": "a@b.com", "keep": 1}}}
    out = redact(payload)
    assert out == {"outer": {"inner": {"email": REDACTED, "keep": 1}}}


def test_list_of_dicts_redaction() -> None:
    payload = {
        "records": [
            {"email": "a@b.com", "id": 1},
            {"email": "c@d.com", "id": 2},
        ]
    }
    out = redact(payload)
    assert out["records"][0] == {"email": REDACTED, "id": 1}
    assert out["records"][1] == {"email": REDACTED, "id": 2}


def test_tuple_preserved_as_tuple() -> None:
    payload = {"ids": (1, 2, 3), "contacts": ({"email": "a@b.com"},)}
    out = redact(payload)
    assert isinstance(out["ids"], tuple)
    assert out["ids"] == (1, 2, 3)
    assert isinstance(out["contacts"], tuple)
    assert out["contacts"][0]["email"] == REDACTED


def test_deeply_nested_mixed_structure() -> None:
    payload = {
        "level1": [
            {"level2": {"level3": [{"email": "deep@pii.com", "ok": 1}]}},
            {"level2": {"name": "Alice"}},
        ],
        "ssn": "123-45-6789",
    }
    out = redact(payload)
    assert out["ssn"] == REDACTED
    assert out["level1"][0]["level2"]["level3"][0]["email"] == REDACTED
    assert out["level1"][0]["level2"]["level3"][0]["ok"] == 1
    assert out["level1"][1]["level2"]["name"] == REDACTED


# --------------------------------------------------------------------- purity
def test_input_is_not_mutated() -> None:
    payload = {
        "email": "a@b.com",
        "records": [{"phone": "123"}],
        "meta": {"name": "Jane"},
    }
    before = json.dumps(payload, sort_keys=True)
    redact(payload)
    after = json.dumps(payload, sort_keys=True)
    assert before == after


def test_returns_new_container() -> None:
    payload = {"email": "a@b.com", "records": [{"phone": "123"}]}
    out = redact(payload)
    assert out is not payload
    assert out["records"] is not payload["records"]


# --------------------------------------------------------------------- fallback
def test_empty_dict() -> None:
    assert redact({}) == {}


def test_empty_list() -> None:
    assert redact([]) == []


def test_none_input_passthrough() -> None:
    assert redact(None) is None


def test_scalar_string_passthrough() -> None:
    # A bare string is not a structured payload — redactor leaves it alone.
    assert redact("a@b.com") == "a@b.com"


def test_unknown_object_passthrough() -> None:
    class Opaque:
        pass

    obj = Opaque()
    assert redact(obj) is obj


def test_missing_fields_no_error() -> None:
    payload = {"only": "safe", "data": {"keep": 1}}
    assert redact(payload) == payload


# --------------------------------------------------------------------- custom
def test_custom_sensitive_fields() -> None:
    redactor = PIIRedactor(sensitive_fields=["token"])
    payload = {"token": "abc", "email": "a@b.com"}
    out = redactor(payload)
    assert out["token"] == REDACTED
    assert out["email"] == "a@b.com"  # not in custom set


def test_custom_replacement_value() -> None:
    redactor = PIIRedactor(replacement="[HIDDEN]")
    assert redactor({"email": "a@b.com"}) == {"email": "[HIDDEN]"}


def test_redactor_is_callable() -> None:
    redactor = PIIRedactor()
    assert redactor({"email": "x"}) == {"email": REDACTED}


# --------------------------------------------------------------------- fuzz
@pytest.mark.parametrize("n", [150])
def test_zero_leakage_across_100_plus_synthetic_samples(n: int) -> None:
    samples = _generate_samples(n)
    assert len(samples) >= 100, "fuzz sample size must be ≥ 100 per acceptance"

    redactor = PIIRedactor()
    for payload, secrets in samples:
        out = redactor(payload)
        # Serialise and scan — guarantees we catch leakage at *any* depth.
        serialised = json.dumps(out)
        for secret in secrets:
            assert secret not in serialised, (
                f"PII leaked in redacted payload: {secret!r} found in {serialised!r}"
            )
        # Sanity: the original payload still contains the secret (purity).
        assert any(secret in json.dumps(payload) for secret in secrets)
