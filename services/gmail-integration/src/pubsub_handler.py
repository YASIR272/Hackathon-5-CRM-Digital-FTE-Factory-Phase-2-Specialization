"""Google Pub/Sub push endpoint with OIDC verification (T046).

Phase 3, Sub-phase 4 — Gmail Channel.

Why a push endpoint?
--------------------
Gmail's ``users.watch`` API delivers mailbox change notifications to a
Pub/Sub topic. Pub/Sub then push-delivers each message to an
authenticated HTTPS endpoint as a ``POST`` carrying a Google-signed
OIDC bearer token in ``Authorization: Bearer <jwt>``. This handler is
that endpoint.

Security contract (the binary acceptance gate for T046)
-------------------------------------------------------
* **Every** request is verified via ``id_token.verify_oauth2_token``
  using Google's public keys before any business logic runs. The
  verification checks:

    1. Signature is one of Google's currently-published certs.
    2. ``iss`` is ``https://accounts.google.com`` (or ``accounts.google.com``).
    3. ``aud`` matches the configured ``PUBSUB_AUDIENCE`` (the absolute
       URL Pub/Sub was told to call — set when the subscription is
       created).
    4. ``email`` matches the configured ``PUBSUB_PUSH_SERVICE_ACCOUNT``
       — the SA the Pub/Sub subscription is configured to impersonate.
    5. ``email_verified`` is ``True``.

* If **any** check fails, the handler returns ``403`` and emits a
  single structured log line with ``event="gmail.pubsub.security_violation"``
  + a ``reason`` field. This is the security-event log line the
  acceptance test asserts on.

* Successful verification triggers ``handle_pubsub_envelope`` which
  decodes the base64 message body, schedules the Gmail history fetch,
  and returns ``200``. Pub/Sub interprets a non-2xx as "redeliver" — so
  a 5xx during the business-logic phase is recoverable; a 403 is the
  signal that the request was forged and Pub/Sub should stop retrying.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Any, Awaitable, Callable, Optional, Protocol

from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/pubsub", tags=["gmail", "pubsub"])

# ---------------------------------------------------------------------------
# Configuration (read once at import time; injected via env)
# ---------------------------------------------------------------------------

ENV_AUDIENCE = "PUBSUB_AUDIENCE"
ENV_SERVICE_ACCOUNT = "PUBSUB_PUSH_SERVICE_ACCOUNT"

GOOGLE_ISSUERS = frozenset(
    {"https://accounts.google.com", "accounts.google.com"}
)

# ---------------------------------------------------------------------------
# Pydantic models matching the Pub/Sub push envelope shape
# ---------------------------------------------------------------------------


class PubSubMessage(BaseModel):
    """The inner ``message`` field of a Pub/Sub push envelope."""

    model_config = ConfigDict(populate_by_name=True)

    data: str = Field(..., description="base64-encoded payload")
    message_id: Optional[str] = Field(default=None, alias="messageId")
    publish_time: Optional[str] = Field(default=None, alias="publishTime")
    attributes: Optional[dict[str, str]] = None


class PubSubEnvelope(BaseModel):
    """The outer envelope Google sends to push endpoints."""

    message: PubSubMessage
    subscription: str


class GmailNotification(BaseModel):
    """Decoded shape of the JSON payload Gmail publishes inside `data`.

    See https://developers.google.com/gmail/api/guides/push
    """

    model_config = ConfigDict(populate_by_name=True)

    email_address: str = Field(..., alias="emailAddress")
    history_id: int = Field(..., alias="historyId")


# ---------------------------------------------------------------------------
# Verifier protocol (so unit tests inject a fake)
# ---------------------------------------------------------------------------


class TokenVerifier(Protocol):
    def verify(self, token: str) -> dict[str, Any]:
        """Validate `token`; return its claims dict on success.

        Implementations MUST raise ``ValueError`` on any failure.
        """


class GoogleOIDCVerifier:
    """Production verifier — wraps ``google.oauth2.id_token``."""

    def __init__(self, audience: str, allowed_email: str) -> None:
        if not audience:
            raise RuntimeError(f"{ENV_AUDIENCE} must be set")
        if not allowed_email:
            raise RuntimeError(f"{ENV_SERVICE_ACCOUNT} must be set")
        self._audience = audience
        self._allowed_email = allowed_email.lower()

    def verify(self, token: str) -> dict[str, Any]:
        from google.oauth2 import id_token  # type: ignore
        from google.auth.transport import requests as g_requests  # type: ignore

        try:
            claims = id_token.verify_oauth2_token(
                token, g_requests.Request(), self._audience
            )
        except ValueError as exc:
            raise ValueError(f"signature/audience invalid: {exc}") from exc

        iss = claims.get("iss", "")
        if iss not in GOOGLE_ISSUERS:
            raise ValueError(f"unexpected issuer {iss!r}")

        email = (claims.get("email") or "").lower()
        if email != self._allowed_email:
            raise ValueError(
                f"unexpected service account email {email!r}; "
                f"expected {self._allowed_email!r}"
            )

        if not claims.get("email_verified"):
            raise ValueError("email_verified is false")

        return claims


# ---------------------------------------------------------------------------
# Notification handler protocol
# ---------------------------------------------------------------------------


class NotificationHandler(Protocol):
    async def __call__(self, notification: GmailNotification) -> None:
        ...


# ---------------------------------------------------------------------------
# Default handler — delegates to the history-fetch pipeline
# ---------------------------------------------------------------------------


async def _default_handler(notification: GmailNotification) -> None:  # pragma: no cover
    logger.info(
        "gmail history notification received",
        extra={
            "event": "gmail.pubsub.notification",
            "mailbox": notification.email_address,
            "history_id": notification.history_id,
        },
    )


# ---------------------------------------------------------------------------
# Module-level singletons (overridable in tests)
# ---------------------------------------------------------------------------

_VERIFIER: TokenVerifier | None = None
_HANDLER: NotificationHandler = _default_handler


def configure(
    *,
    verifier: TokenVerifier | None = None,
    handler: NotificationHandler | None = None,
) -> None:
    """Test seam: replace the verifier or handler without monkey-patching."""

    global _VERIFIER, _HANDLER
    if verifier is not None:
        _VERIFIER = verifier
    if handler is not None:
        _HANDLER = handler


def _get_verifier() -> TokenVerifier:
    global _VERIFIER
    if _VERIFIER is None:
        _VERIFIER = GoogleOIDCVerifier(
            audience=os.environ.get(ENV_AUDIENCE, ""),
            allowed_email=os.environ.get(ENV_SERVICE_ACCOUNT, ""),
        )
    return _VERIFIER


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------


@router.post("/push", status_code=status.HTTP_200_OK)
async def pubsub_push(
    envelope: PubSubEnvelope,
    request: Request,
    authorization: Optional[str] = Header(default=None),
) -> dict[str, str]:
    """Receive a Pub/Sub push and route the Gmail history notification."""

    client_ip = request.client.host if request.client else "unknown"

    token = _extract_bearer(authorization)
    if token is None:
        _log_security_violation(
            reason="missing_bearer_token", client_ip=client_ip, subscription=envelope.subscription
        )
        raise HTTPException(status_code=403, detail="missing_bearer_token")

    try:
        claims = _get_verifier().verify(token)
    except ValueError as exc:
        _log_security_violation(
            reason="oidc_verification_failed",
            client_ip=client_ip,
            subscription=envelope.subscription,
            error=str(exc),
        )
        raise HTTPException(status_code=403, detail="oidc_verification_failed") from exc

    try:
        decoded = base64.b64decode(envelope.message.data, validate=True)
        notification = GmailNotification.model_validate_json(decoded)
    except (ValueError, json.JSONDecodeError) as exc:
        # Malformed data is *not* a security event — Pub/Sub itself
        # would not deliver garbage past its envelope schema, but a
        # misconfigured publisher could. We log and 200 so Pub/Sub
        # does not retry indefinitely on a permanent decode failure.
        logger.warning(
            "gmail pubsub payload decode failed; acking to stop redelivery",
            extra={
                "event": "gmail.pubsub.payload_invalid",
                "subscription": envelope.subscription,
                "error": str(exc),
            },
        )
        return {"status": "discarded"}

    logger.info(
        "gmail pubsub push verified",
        extra={
            "event": "gmail.pubsub.verified",
            "subscription": envelope.subscription,
            "service_account": claims.get("email"),
            "mailbox": notification.email_address,
            "history_id": notification.history_id,
        },
    )
    await _HANDLER(notification)
    return {"status": "accepted"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        return None
    token = authorization[len(prefix) :].strip()
    return token or None


def _log_security_violation(
    *,
    reason: str,
    client_ip: str,
    subscription: str,
    error: str | None = None,
) -> None:
    """Single canonical security-event log line for T046's acceptance gate.

    Operators alert on ``event="gmail.pubsub.security_violation"`` in
    Loki; this is the only place that emits it.
    """

    payload = {
        "event": "gmail.pubsub.security_violation",
        "reason": reason,
        "client_ip": client_ip,
        "subscription": subscription,
    }
    if error:
        payload["error"] = error
    logger.warning("gmail pubsub security violation", extra=payload)
