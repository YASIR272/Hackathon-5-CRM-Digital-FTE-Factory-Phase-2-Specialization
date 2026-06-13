"""Twilio WhatsApp webhook receiver (T056).

Phase 3, Sub-phase 5 — WhatsApp Channel.

Why a webhook receiver?
-----------------------
Twilio delivers inbound WhatsApp messages (and status callbacks for
outbound sends) as ``application/x-www-form-urlencoded`` POSTs to a
configured callback URL. This module is that endpoint.

Security contract (the binary acceptance gate for T056)
-------------------------------------------------------
* **Every** POST is verified via :class:`signature.SignatureValidator`
  before any business logic runs. The validator (T057) checks the
  ``X-Twilio-Signature`` header against an HMAC-SHA1 of the request
  URL + sorted form parameters keyed by the Twilio account auth
  token.
* If the signature is missing, malformed, or does not match, the
  handler returns ``403`` and emits exactly one structured log line
  with ``event="whatsapp.webhook.security_violation"`` plus a
  ``reason`` field. This is the canonical security-event log line
  the acceptance test asserts on (mirrors the Gmail T046 pattern).
* Successful verification dispatches to the
  :class:`MessageHandler` configured for the router. The handler is
  expected to (a) claim the ``MessageSid`` against
  ``processed_messages`` (T058) and (b) on first-claim, write the
  ticket + interaction rows. Duplicate deliveries short-circuit
  inside the handler, before any side-effect runs.

Public-URL reconstruction
-------------------------
The signature is computed against the **fully-qualified URL** Twilio
POSTed to. Behind an ingress that terminates TLS, the ASGI scope
sees ``http://`` and the upstream pod's hostname — neither of which
matches what Twilio signed. Two escape hatches:

1. ``WHATSAPP_PUBLIC_BASE_URL`` (env): if set, the receiver builds
   the canonical URL as ``<base>/whatsapp/webhook``. This is the
   production path — the operator pins the URL exactly as it was
   configured in the Twilio console.
2. Otherwise the receiver reconstructs the URL from the request,
   honouring ``X-Forwarded-Proto`` and ``X-Forwarded-Host``. This
   keeps local dev (``uvicorn`` directly behind no proxy) working.

The honoured forwarded-headers list mirrors what the Next.js proxy
sets in the webform path (T032), so the trust boundary is the same.

Idempotency
-----------
This module is **deliberately replay-agnostic**. Twilio guarantees
at-least-once delivery and the ``MessageSid`` dedup contract is
T058's responsibility. The receiver dispatches every signed payload
to the configured handler; the handler decides whether the call is
a first-claim or a duplicate.
"""

from __future__ import annotations

import logging
import os
from typing import Awaitable, Callable, Mapping, Optional, Protocol
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request, Response, status

# Allow the module to be loaded both as a package
# (``services.whatsapp_integration.src.webhook``) and as a standalone
# file via the importlib pattern used by the gmail-integration tests.
# Both paths land on the same :mod:`signature` module.
try:  # pragma: no cover - import path varies by harness
    from . import signature as _sig
except ImportError:  # pragma: no cover - standalone-load path
    import importlib.util
    import sys
    from pathlib import Path

    if "whatsapp_signature" in sys.modules:
        _sig = sys.modules["whatsapp_signature"]
    else:
        _SIG_PATH = Path(__file__).resolve().parent / "signature.py"
        _spec = importlib.util.spec_from_file_location(
            "whatsapp_signature", _SIG_PATH
        )
        assert _spec and _spec.loader
        _sig = importlib.util.module_from_spec(_spec)
        sys.modules["whatsapp_signature"] = _sig
        _spec.loader.exec_module(_sig)


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/whatsapp", tags=["whatsapp", "webhook"])

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ENV_AUTH_TOKEN = "TWILIO_AUTH_TOKEN"
ENV_PREVIOUS_AUTH_TOKEN = "TWILIO_PREVIOUS_AUTH_TOKEN"
ENV_PUBLIC_BASE_URL = "WHATSAPP_PUBLIC_BASE_URL"

WEBHOOK_PATH = "/whatsapp/webhook"

CORRELATION_HEADER = "x-correlation-id"

SECURITY_EVENT = "whatsapp.webhook.security_violation"


# ---------------------------------------------------------------------------
# Handler protocol
# ---------------------------------------------------------------------------


class WhatsAppMessage(dict):
    """Type marker for the inbound message payload.

    Twilio's webhook is form-encoded and the field set varies by
    message type (text, media, location, etc.). We pass the
    parameter mapping through as-is rather than coercing into a
    rigid Pydantic model — a pinned schema would either break on a
    new Twilio field or grow into a wrapper that adds no value over
    ``dict[str, str]``. The handler is expected to read the keys it
    cares about (``MessageSid``, ``From``, ``To``, ``Body``,
    ``NumMedia``, ``ProfileName``, …) and ignore the rest.
    """


class MessageHandler(Protocol):
    """Callback the router dispatches verified messages to.

    The handler is responsible for the dedup claim (T058) and the
    ticket + interaction writes. It MUST be idempotent across
    duplicate ``MessageSid`` values.
    """

    async def __call__(
        self,
        message: WhatsAppMessage,
        *,
        correlation_id: str,
    ) -> None:
        ...


async def _default_handler(
    message: WhatsAppMessage, *, correlation_id: str
) -> None:  # pragma: no cover - default no-op
    logger.info(
        "whatsapp message received (default handler)",
        extra={
            "event": "whatsapp.webhook.received",
            "message_sid": message.get("MessageSid"),
            "from": message.get("From"),
            "correlation_id": correlation_id,
        },
    )


# ---------------------------------------------------------------------------
# Module-level singletons (overridable in tests)
# ---------------------------------------------------------------------------

_VALIDATOR: Optional[_sig.SignatureValidator] = None
_HANDLER: MessageHandler = _default_handler
_PUBLIC_BASE_URL: Optional[str] = None


def configure(
    *,
    validator: _sig.SignatureValidator | None = None,
    handler: MessageHandler | None = None,
    public_base_url: str | None = None,
) -> None:
    """Test seam: replace the validator, handler, or public base URL.

    Mirrors :func:`gmail_integration.pubsub_handler.configure` so the
    integration tests don't need to monkey-patch module globals.
    """

    global _VALIDATOR, _HANDLER, _PUBLIC_BASE_URL
    if validator is not None:
        _VALIDATOR = validator
    if handler is not None:
        _HANDLER = handler
    if public_base_url is not None:
        _PUBLIC_BASE_URL = public_base_url.rstrip("/")


def reset_for_tests() -> None:
    """Restore module-level singletons to their pristine defaults.

    Test fixtures call this between cases so the previous test's
    `configure(...)` doesn't bleed into the next one.
    """

    global _VALIDATOR, _HANDLER, _PUBLIC_BASE_URL
    _VALIDATOR = None
    _HANDLER = _default_handler
    _PUBLIC_BASE_URL = None


def _get_validator() -> _sig.SignatureValidator:
    global _VALIDATOR
    if _VALIDATOR is None:
        token = os.environ.get(ENV_AUTH_TOKEN, "")
        if not token:
            raise RuntimeError(
                f"{ENV_AUTH_TOKEN} must be set before the WhatsApp webhook "
                "handles its first request"
            )
        previous = os.environ.get(ENV_PREVIOUS_AUTH_TOKEN) or None
        _VALIDATOR = _sig.TwilioSignatureValidator(
            token, previous_auth_token=previous
        )
    return _VALIDATOR


def _get_public_base_url() -> Optional[str]:
    global _PUBLIC_BASE_URL
    if _PUBLIC_BASE_URL is not None:
        return _PUBLIC_BASE_URL
    env = os.environ.get(ENV_PUBLIC_BASE_URL)
    if env:
        _PUBLIC_BASE_URL = env.rstrip("/")
    return _PUBLIC_BASE_URL


# ---------------------------------------------------------------------------
# URL reconstruction
# ---------------------------------------------------------------------------


def _reconstruct_url(request: Request) -> str:
    """Return the URL Twilio POSTed to, as Twilio signed it.

    Strategy (in order):

    1. ``WHATSAPP_PUBLIC_BASE_URL`` env / configured override → use
       it verbatim (operator-pinned, exact match against the Twilio
       console).
    2. Forwarded headers (``X-Forwarded-Proto`` / ``X-Forwarded-Host``)
       — produced by the ingress.
    3. Fall back to the request's own scheme + host (local dev).
    """

    base = _get_public_base_url()
    if base:
        # Preserve query string — Twilio includes it in the signed URL
        # if any was configured.
        query = request.url.query
        url = f"{base}{request.url.path}"
        if query:
            url = f"{url}?{query}"
        return url

    headers = request.headers
    proto = headers.get("x-forwarded-proto") or request.url.scheme
    host = headers.get("x-forwarded-host") or headers.get("host") or ""
    if not host:
        return str(request.url)

    parsed = urlparse(str(request.url))
    rebuilt = f"{proto}://{host}{parsed.path}"
    if parsed.query:
        rebuilt = f"{rebuilt}?{parsed.query}"
    return rebuilt


# ---------------------------------------------------------------------------
# Logging helpers
# ---------------------------------------------------------------------------


def _log_security_violation(
    *,
    reason: str,
    request: Request,
    correlation_id: str,
    message_sid: str | None,
    error: str | None = None,
) -> None:
    """Single canonical security-event log line for T056's acceptance gate.

    Mirrors the Gmail T046 pattern: one event name, one place that
    emits it, structured fields suitable for a Loki/Grafana alert.
    """

    payload = {
        "event": SECURITY_EVENT,
        "reason": reason,
        "client_ip": request.client.host if request.client else "unknown",
        "path": request.url.path,
        "correlation_id": correlation_id,
    }
    if message_sid:
        payload["message_sid"] = message_sid
    if error:
        payload["error"] = error
    logger.warning("whatsapp webhook security violation", extra=payload)


def _resolve_correlation_id(
    request: Request, params: Mapping[str, str]
) -> str:
    """Return the correlation_id for this request.

    Three sources in priority order:

    1. ``X-Correlation-Id`` header — set by the ingress for traffic
       that already carries one (e.g. an end-to-end test seeding the
       ID).
    2. ``MessageSid`` from the form body — Twilio's stable identifier
       for the message; gives every log line on the inbound side a
       common key without having to invent one.
    3. ``"unknown"`` — pure defensive default; should never happen
       because Twilio always sends ``MessageSid``.
    """

    header = request.headers.get(CORRELATION_HEADER)
    if header:
        return header
    sid = params.get("MessageSid")
    if sid:
        return sid
    return "unknown"


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def whatsapp_webhook(request: Request) -> Response:
    """Receive a Twilio WhatsApp inbound message.

    Returns ``200`` with an empty body on success — Twilio treats any
    2xx as ack and will not retry. Returns ``403`` on any signature
    failure; Twilio retries 5xx but treats 403 as fatal-for-this-
    delivery (which is what we want — a forged or mis-signed payload
    should not be re-processed).
    """

    # Read the form body once. Reading twice (e.g. for an audit log)
    # is a Starlette gotcha — the body stream is consumed.
    form = await request.form()
    params: dict[str, str] = {k: str(v) for k, v in form.multi_items()}

    correlation_id = _resolve_correlation_id(request, params)
    sig_header = request.headers.get(_sig.SIGNATURE_HEADER)
    url = _reconstruct_url(request)

    try:
        _get_validator().verify(url=url, params=params, signature=sig_header)
    except _sig.SignatureVerificationError as exc:
        _log_security_violation(
            reason=exc.reason,
            request=request,
            correlation_id=correlation_id,
            message_sid=params.get("MessageSid"),
            error=str(exc),
        )
        raise HTTPException(status_code=403, detail=exc.reason) from exc
    except RuntimeError as exc:
        # Misconfiguration (missing TWILIO_AUTH_TOKEN). Treat as a
        # security violation so the alert fires — a webhook with no
        # token effectively fails open.
        _log_security_violation(
            reason=_sig.REASON_EMPTY_AUTH_TOKEN,
            request=request,
            correlation_id=correlation_id,
            message_sid=params.get("MessageSid"),
            error=str(exc),
        )
        raise HTTPException(status_code=403, detail=_sig.REASON_EMPTY_AUTH_TOKEN)

    logger.info(
        "whatsapp webhook verified",
        extra={
            "event": "whatsapp.webhook.verified",
            "message_sid": params.get("MessageSid"),
            "from": params.get("From"),
            "to": params.get("To"),
            "num_media": params.get("NumMedia"),
            "correlation_id": correlation_id,
        },
    )

    await _HANDLER(WhatsAppMessage(params), correlation_id=correlation_id)

    # Twilio's webhook contract is "any 2xx ack". The body MAY be
    # TwiML; we return an empty 204-equivalent (200 with no body) and
    # leave outbound-reply rendering to T059.
    return Response(status_code=200, media_type="application/xml")


__all__ = [
    "CORRELATION_HEADER",
    "ENV_AUTH_TOKEN",
    "ENV_PREVIOUS_AUTH_TOKEN",
    "ENV_PUBLIC_BASE_URL",
    "MessageHandler",
    "SECURITY_EVENT",
    "WEBHOOK_PATH",
    "WhatsAppMessage",
    "configure",
    "reset_for_tests",
    "router",
]
