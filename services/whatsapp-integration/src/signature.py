"""Twilio request-signature helper (T057).

Phase 3, Sub-phase 5 — WhatsApp Channel.

Why a standalone module?
------------------------
The acceptance gate for T057 is "≥ 10 unit tests cover correct sig,
wrong auth token, wrong URL, wrong body, missing header" — i.e. the
HMAC primitive must be reachable in unit scope without dragging in
FastAPI, asyncpg, or a live Twilio account. Splitting the
verification primitive out of the webhook receiver (T056) gives the
test suite a tight target and gives the receiver a single, mockable
seam.

Algorithm (per Twilio's published spec)
---------------------------------------
1. Take the **fully-qualified URL** Twilio POSTed to (scheme + host
   + path + query — exactly what the receiver was reachable at,
   including any port if non-default). The URL MUST match what was
   configured in the Twilio console; a single character of drift
   (``http`` vs ``https``, trailing slash, ``%`` encoding) breaks
   the signature.
2. For ``application/x-www-form-urlencoded`` POSTs (every Twilio
   webhook), append every form parameter sorted by name as
   ``name + value`` with no separators.
3. Compute ``HMAC-SHA1`` over that string using the **Twilio account
   auth token** as the key.
4. Base64-encode the digest.
5. Compare in constant time (``hmac.compare_digest``) against the
   ``X-Twilio-Signature`` header Twilio attached to the request.

Reference: https://www.twilio.com/docs/usage/security#validating-requests

Threat model the signature defends against
------------------------------------------
* **Forgery**: an attacker cannot mint a valid signature without the
  auth token, so a webhook landing on the public URL with a bad
  signature is one of three things: (a) a misconfiguration on
  Twilio's side, (b) a stale URL after a token rotation, or
  (c) an attacker. All three converge on the same response: 403 +
  one canonical security-event log line. The receiver (T056) emits
  ``event="whatsapp.webhook.security_violation"``; this module just
  surfaces the *reason*.
* **Replay**: signatures alone do **not** stop replay — a valid
  signed payload posted twice still validates twice. That's why
  T058 layers idempotency-by-MessageSid on top of the signature
  gate. This module is deliberately replay-agnostic.

House-style notes (mirrors gmail-integration T046)
--------------------------------------------------
* Pure stdlib (``hmac``, ``hashlib``, ``base64``, ``urllib.parse``)
  — no ``twilio`` SDK dependency in the verification path. The SDK
  ships its own ``RequestValidator``; we re-implement the primitive
  to keep the dependency surface small and the unit tests pure.
* Protocol-driven (``SignatureValidator``) so the webhook receiver
  can inject a fake validator in tests without monkey-patching the
  module-level helpers.
* Single canonical exception type (``SignatureVerificationError``)
  with a structured ``reason`` field so the receiver's
  security-event log line carries a consistent vocabulary.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
from typing import Iterable, Mapping, Protocol
from urllib.parse import urlparse, urlunparse

logger = logging.getLogger(__name__)

# The header Twilio attaches to every signed request.
SIGNATURE_HEADER = "X-Twilio-Signature"

# Stable vocabulary for the ``reason`` field on the security-event
# log line. The webhook receiver (T056) re-uses these verbatim so a
# single Loki query covers every signature failure mode.
REASON_MISSING_HEADER = "missing_signature_header"
REASON_EMPTY_AUTH_TOKEN = "empty_auth_token"
REASON_SIGNATURE_MISMATCH = "signature_mismatch"

ALL_REASONS = frozenset(
    {
        REASON_MISSING_HEADER,
        REASON_EMPTY_AUTH_TOKEN,
        REASON_SIGNATURE_MISMATCH,
    }
)


class SignatureVerificationError(ValueError):
    """Raised when a Twilio signature fails verification.

    Carries a ``reason`` from :data:`ALL_REASONS` so callers (the
    T056 webhook receiver) can route the failure to the canonical
    security-event log line without re-classifying the error string.
    """

    def __init__(self, reason: str, message: str | None = None) -> None:
        if reason not in ALL_REASONS:
            raise ValueError(
                f"reason must be one of {sorted(ALL_REASONS)}; got {reason!r}"
            )
        super().__init__(message or reason)
        self.reason = reason


class SignatureValidator(Protocol):
    """Public interface the webhook receiver codes against.

    A production implementation (:class:`TwilioSignatureValidator`)
    holds the auth token; a fake implementation in tests can accept
    or reject signatures without ever touching real cryptography.
    """

    def verify(
        self,
        *,
        url: str,
        params: Mapping[str, str],
        signature: str | None,
    ) -> None:
        """Raise :class:`SignatureVerificationError` on failure.

        Returns ``None`` on success — the absence of an exception is
        the success signal so the caller cannot accidentally treat a
        falsy return as "valid".
        """


def compute_signature(
    *,
    auth_token: str,
    url: str,
    params: Mapping[str, str] | Iterable[tuple[str, str]],
) -> str:
    """Compute the Twilio signature for ``url`` + ``params``.

    Pure function — no I/O, no logging, no side-effects. The webhook
    receiver does not call this directly; the unit tests do, both as
    a test-fixture builder ("sign this with the right token, then
    show the receiver accepts it") and as a regression target
    ("changing the URL by one character changes the signature").
    """

    if auth_token == "":
        raise SignatureVerificationError(
            REASON_EMPTY_AUTH_TOKEN,
            "auth_token must be non-empty to compute a Twilio signature",
        )

    # Normalise ``params`` into a deterministic name-sorted list of
    # (name, value) pairs. Twilio's spec is "sort by name" — for
    # repeated names the spec is silent, but the SDK sorts the full
    # (name, value) tuple, which is the only stable behaviour against
    # multi-valued form fields. We mirror that.
    if isinstance(params, Mapping):
        items = list(params.items())
    else:
        items = list(params)
    items.sort(key=lambda kv: (kv[0], kv[1]))

    payload = url + "".join(f"{name}{value}" for name, value in items)
    digest = hmac.new(
        auth_token.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    return base64.b64encode(digest).decode("ascii")


def normalise_url(url: str) -> str:
    """Strip the default port from a URL for signature comparison.

    Twilio signs the URL exactly as it was configured in the console
    (or as it appears on the request). Most real deployments terminate
    TLS at an ingress and the upstream URL the receiver reconstructs
    has no port. This helper canonicalises the two equivalent forms
    (``https://host/path`` and ``https://host:443/path``) so a
    deployment that adds an explicit ``:443`` to the configured URL
    still validates. Custom ports (``:8443``) are preserved.

    Returned URL is otherwise byte-for-byte identical to the input —
    no path normalisation, no case folding, no query reordering. The
    signature is sensitive to all of those.
    """

    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return url

    netloc = parsed.netloc
    host_part, _, port_part = netloc.rpartition(":")
    if host_part and port_part.isdigit():
        port = int(port_part)
        if (parsed.scheme == "https" and port == 443) or (
            parsed.scheme == "http" and port == 80
        ):
            netloc = host_part

    return urlunparse(parsed._replace(netloc=netloc))


def constant_time_equal(a: str, b: str) -> bool:
    """Constant-time equality on two ASCII strings.

    Wraps :func:`hmac.compare_digest` so the receiver and the unit
    tests share one side-channel-safe comparison primitive instead of
    each call site reaching for ``==``.
    """

    return hmac.compare_digest(a.encode("ascii"), b.encode("ascii"))


class TwilioSignatureValidator:
    """Production implementation of :class:`SignatureValidator`.

    The auth token is captured at construction and never logged or
    surfaced via :meth:`__repr__`; a misconfigured handler that tries
    to emit the validator into a structured log line gets a fixed
    placeholder, never the secret.

    The validator also accepts an optional second auth token — used
    during a Twilio rotation window so the previously-valid signature
    keeps verifying for the few minutes between issuing the new token
    and updating every webhook configuration on Twilio's side. This
    mirrors the dual-key pattern used by Twilio's own SDK.
    """

    __slots__ = ("_primary", "_secondary", "_normalise")

    def __init__(
        self,
        auth_token: str,
        *,
        previous_auth_token: str | None = None,
        normalise_default_port: bool = True,
    ) -> None:
        if not auth_token:
            raise ValueError("auth_token must be non-empty")
        self._primary = auth_token
        self._secondary = previous_auth_token or None
        self._normalise = normalise_default_port

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return "TwilioSignatureValidator(auth_token=<redacted>)"

    def verify(
        self,
        *,
        url: str,
        params: Mapping[str, str],
        signature: str | None,
    ) -> None:
        if not signature:
            raise SignatureVerificationError(
                REASON_MISSING_HEADER,
                "X-Twilio-Signature header is missing or empty",
            )

        candidate_urls = [url]
        if self._normalise:
            normalised = normalise_url(url)
            if normalised != url:
                candidate_urls.append(normalised)

        candidate_tokens = [self._primary]
        if self._secondary:
            candidate_tokens.append(self._secondary)

        for token in candidate_tokens:
            for candidate_url in candidate_urls:
                expected = compute_signature(
                    auth_token=token, url=candidate_url, params=params
                )
                if constant_time_equal(expected, signature):
                    return

        raise SignatureVerificationError(
            REASON_SIGNATURE_MISMATCH,
            "Twilio signature did not match any accepted (url, token) pair",
        )


__all__ = [
    "ALL_REASONS",
    "REASON_EMPTY_AUTH_TOKEN",
    "REASON_MISSING_HEADER",
    "REASON_SIGNATURE_MISMATCH",
    "SIGNATURE_HEADER",
    "SignatureValidator",
    "SignatureVerificationError",
    "TwilioSignatureValidator",
    "compute_signature",
    "constant_time_equal",
    "normalise_url",
]
