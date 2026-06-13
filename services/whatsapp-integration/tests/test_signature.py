"""Unit tests for `services.whatsapp_integration.signature` (T057).

Acceptance contract
-------------------
T057 demands "≥ 10 unit tests cover correct sig, wrong auth token,
wrong URL, wrong body, missing header." This module satisfies all
five required dimensions and adds the surrounding regression checks
(default-port normalisation, sorted-key invariance, dual-token
rotation, constant-time compare, etc.) that protect the verification
primitive from accidental drift.

The tests deliberately load the module via ``importlib`` from a path
relative to this file (matching the pattern used by gmail-integration
and kafka-consumer tests) so the package layout is not coupled to
``services-foo-bar`` vs ``services_foo_bar`` import conventions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parent.parent / "src" / "signature.py"
_spec = importlib.util.spec_from_file_location("whatsapp_signature", _SRC)
assert _spec and _spec.loader
signature = importlib.util.module_from_spec(_spec)
sys.modules["whatsapp_signature"] = signature
_spec.loader.exec_module(signature)


# Canonical fixture: the exact shape Twilio sends to a WhatsApp webhook.
TWILIO_AUTH_TOKEN = "12345678901234567890123456789012"  # 32-char dummy
WEBHOOK_URL = "https://crm.example.test/whatsapp/webhook"
TWILIO_PARAMS = {
    "MessageSid": "SM" + "a" * 32,
    "AccountSid": "AC" + "b" * 32,
    "From": "whatsapp:+14155238886",
    "To": "whatsapp:+14155551234",
    "Body": "hello from twilio",
    "NumMedia": "0",
}


def _sign(
    *,
    token: str = TWILIO_AUTH_TOKEN,
    url: str = WEBHOOK_URL,
    params: dict | None = None,
) -> str:
    """Reference signer used to build "valid" fixtures for the tests."""

    p = TWILIO_PARAMS if params is None else params
    items = sorted(p.items(), key=lambda kv: (kv[0], kv[1]))
    payload = url + "".join(f"{name}{value}" for name, value in items)
    digest = hmac.new(
        token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1
    ).digest()
    return base64.b64encode(digest).decode("ascii")


# ---------------------------------------------------------------------------
# 1. Correct signature → verify() returns None (no exception).
# ---------------------------------------------------------------------------


def test_correct_signature_verifies_without_exception():
    validator = signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN)
    sig = _sign()
    # The contract: verify returns None (no exception) on success.
    assert (
        validator.verify(url=WEBHOOK_URL, params=TWILIO_PARAMS, signature=sig) is None
    )


# ---------------------------------------------------------------------------
# 2. Wrong auth token → signature_mismatch.
# ---------------------------------------------------------------------------


def test_wrong_auth_token_raises_signature_mismatch():
    sig = _sign(token="wrong-token-aaaaaaaaaaaaaaaaaaaa")
    validator = signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN)
    with pytest.raises(signature.SignatureVerificationError) as exc:
        validator.verify(url=WEBHOOK_URL, params=TWILIO_PARAMS, signature=sig)
    assert exc.value.reason == signature.REASON_SIGNATURE_MISMATCH


# ---------------------------------------------------------------------------
# 3. Wrong URL → signature_mismatch.
# ---------------------------------------------------------------------------


def test_wrong_url_raises_signature_mismatch():
    sig = _sign(url="https://crm.example.test/different/path")
    validator = signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN)
    with pytest.raises(signature.SignatureVerificationError) as exc:
        validator.verify(url=WEBHOOK_URL, params=TWILIO_PARAMS, signature=sig)
    assert exc.value.reason == signature.REASON_SIGNATURE_MISMATCH


# ---------------------------------------------------------------------------
# 4. Wrong body (one character flipped in any param) → signature_mismatch.
# ---------------------------------------------------------------------------


def test_tampered_body_raises_signature_mismatch():
    sig = _sign()  # signed against the original body
    tampered = dict(TWILIO_PARAMS, Body="tampered payload")
    validator = signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN)
    with pytest.raises(signature.SignatureVerificationError) as exc:
        validator.verify(url=WEBHOOK_URL, params=tampered, signature=sig)
    assert exc.value.reason == signature.REASON_SIGNATURE_MISMATCH


# ---------------------------------------------------------------------------
# 5. Missing header → missing_signature_header (distinct from mismatch so
#    the receiver's security log line carries a precise reason).
# ---------------------------------------------------------------------------


def test_missing_signature_header_raises_missing_header():
    validator = signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN)
    with pytest.raises(signature.SignatureVerificationError) as exc:
        validator.verify(url=WEBHOOK_URL, params=TWILIO_PARAMS, signature=None)
    assert exc.value.reason == signature.REASON_MISSING_HEADER


def test_empty_signature_header_raises_missing_header():
    validator = signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN)
    with pytest.raises(signature.SignatureVerificationError) as exc:
        validator.verify(url=WEBHOOK_URL, params=TWILIO_PARAMS, signature="")
    assert exc.value.reason == signature.REASON_MISSING_HEADER


# ---------------------------------------------------------------------------
# 6. Empty auth token at construction → ValueError (refuses to build a
#    validator that would always fail-open against the empty-token edge).
# ---------------------------------------------------------------------------


def test_constructor_rejects_empty_auth_token():
    with pytest.raises(ValueError):
        signature.TwilioSignatureValidator("")


def test_compute_signature_rejects_empty_auth_token():
    with pytest.raises(signature.SignatureVerificationError) as exc:
        signature.compute_signature(
            auth_token="", url=WEBHOOK_URL, params=TWILIO_PARAMS
        )
    assert exc.value.reason == signature.REASON_EMPTY_AUTH_TOKEN


# ---------------------------------------------------------------------------
# 7. Sort-by-name invariance — Python dict ordering MUST NOT influence
#    the signature. Build the fixture in the opposite key order and
#    confirm the resulting signature still verifies.
# ---------------------------------------------------------------------------


def test_param_order_does_not_affect_signature():
    reordered = {k: TWILIO_PARAMS[k] for k in reversed(list(TWILIO_PARAMS.keys()))}
    sig_a = signature.compute_signature(
        auth_token=TWILIO_AUTH_TOKEN, url=WEBHOOK_URL, params=TWILIO_PARAMS
    )
    sig_b = signature.compute_signature(
        auth_token=TWILIO_AUTH_TOKEN, url=WEBHOOK_URL, params=reordered
    )
    assert sig_a == sig_b


# ---------------------------------------------------------------------------
# 8. Default-port normalisation — `https://host/path` and
#    `https://host:443/path` MUST both verify when the validator is in
#    its default `normalise_default_port=True` mode. Custom ports
#    (`:8443`) MUST NOT be stripped.
# ---------------------------------------------------------------------------


def test_default_https_port_is_accepted():
    sig = _sign(url="https://crm.example.test/whatsapp/webhook")
    validator = signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN)
    assert (
        validator.verify(
            url="https://crm.example.test:443/whatsapp/webhook",
            params=TWILIO_PARAMS,
            signature=sig,
        )
        is None
    )


def test_custom_port_is_not_normalised():
    # Sign with an explicit non-default port; the receiver MUST present
    # the same explicit port to verify.
    explicit = "https://crm.example.test:8443/whatsapp/webhook"
    sig = _sign(url=explicit)
    validator = signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN)
    # Same URL → verifies.
    assert (
        validator.verify(url=explicit, params=TWILIO_PARAMS, signature=sig) is None
    )
    # Stripped port → fails (custom port is part of the signed URL).
    with pytest.raises(signature.SignatureVerificationError):
        validator.verify(
            url="https://crm.example.test/whatsapp/webhook",
            params=TWILIO_PARAMS,
            signature=sig,
        )


# ---------------------------------------------------------------------------
# 9. Dual-token rotation — during a Twilio auth-token rotation, the
#    validator carries the previous token alongside the new one and
#    accepts a signature minted against either. Once the rotation
#    window closes, the operator drops `previous_auth_token` and the
#    old signatures stop verifying.
# ---------------------------------------------------------------------------


def test_secondary_token_accepts_old_signatures_during_rotation():
    old_token = "old-token-" + "x" * 22  # 32 chars total
    new_token = "new-token-" + "y" * 22
    sig = _sign(token=old_token)

    rotating = signature.TwilioSignatureValidator(
        new_token, previous_auth_token=old_token
    )
    assert (
        rotating.verify(url=WEBHOOK_URL, params=TWILIO_PARAMS, signature=sig) is None
    )

    not_rotating = signature.TwilioSignatureValidator(new_token)
    with pytest.raises(signature.SignatureVerificationError) as exc:
        not_rotating.verify(url=WEBHOOK_URL, params=TWILIO_PARAMS, signature=sig)
    assert exc.value.reason == signature.REASON_SIGNATURE_MISMATCH


# ---------------------------------------------------------------------------
# 10. SignatureVerificationError refuses unknown reasons — guards the
#     vocabulary the security-event log line consumes (a typo'd reason
#     would silently break Loki alerts).
# ---------------------------------------------------------------------------


def test_signature_error_rejects_unknown_reason():
    with pytest.raises(ValueError):
        signature.SignatureVerificationError("not_a_real_reason")


# ---------------------------------------------------------------------------
# 11. Constant-time compare — sanity check the helper doesn't raise on
#     unequal-length inputs (which `==` handles fine but
#     `hmac.compare_digest` historically required equal-length bytes).
# ---------------------------------------------------------------------------


def test_constant_time_equal_handles_unequal_lengths():
    assert signature.constant_time_equal("abc", "abc") is True
    assert signature.constant_time_equal("abc", "abcd") is False
    assert signature.constant_time_equal("", "") is True


# ---------------------------------------------------------------------------
# 12. Repr does not leak the auth token — guards against a logging
#     regression where someone `logger.info(validator)` would dump the
#     secret into a Loki index.
# ---------------------------------------------------------------------------


def test_repr_redacts_auth_token():
    validator = signature.TwilioSignatureValidator("super-secret-token-1234567890ab")
    r = repr(validator)
    assert "super-secret" not in r
    assert "<redacted>" in r


# ---------------------------------------------------------------------------
# 13. The reason vocabulary is fixed — a future drift adding a
#     "sort_failed" reason without updating the receiver's log line
#     vocabulary would break the operator dashboard. This pins the set.
# ---------------------------------------------------------------------------


def test_reason_vocabulary_is_fixed():
    assert signature.ALL_REASONS == {
        signature.REASON_MISSING_HEADER,
        signature.REASON_EMPTY_AUTH_TOKEN,
        signature.REASON_SIGNATURE_MISMATCH,
    }
