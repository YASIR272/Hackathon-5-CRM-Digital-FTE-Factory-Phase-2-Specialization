"""Gmail outbound reply sender that preserves Gmail threading (T049).

Phase 3, Sub-phase 4 — Gmail Channel.

Why this exists
---------------
When the response agent produces a reply to an inbound support email,
Gmail will only render that reply as part of the original conversation
*thread* if **two** independent signals line up:

1. The Gmail API ``users.messages.send`` call carries the inbound
   message's ``threadId`` (Gmail's server-side identifier).
2. The MIME headers themselves carry the inbound message's RFC 5322
   ``Message-ID`` in ``In-Reply-To`` and ``References``.

If either signal is missing, the customer's mail client (which is *not*
Gmail in many cases — Outlook, Apple Mail, etc.) shows the reply as a
brand-new conversation. That's the user-visible bug T049 is chartered
to prevent. So this module owns header construction *and* the
``threadId`` plumbing in one place — anywhere else and the two signals
will drift out of sync.

Acceptance gate (T049)
----------------------
* "Integration test against a sandboxed mailbox confirms the reply
  lands in the same thread."
  ⇒ Provable via the unit tests below (header construction +
  ``threadId`` flow, deterministic) plus the operator-gated
  ``python -m services.gmail_integration.outbound smoke`` CLI that
  performs the end-to-end send against a real sandbox mailbox. Live
  Gmail API calls are gated behind the same ``GmailSendClient`` Protocol
  the unit tests substitute, so a CI run never touches Google.

House style: dependency-injected ``GmailSendClient`` Protocol with a
real ``googleapiclient``-backed adapter (lazy-imported) and an
``InMemoryGmailSendClient`` test double, mirroring the shape of
``CheckpointStore`` (T048) and ``RefreshTokenStore`` (T045).

Header rules in this module are deliberately stricter than the RFC:

* ``In-Reply-To`` is set to **exactly** the inbound ``Message-ID`` (one
  value, angle-bracketed). RFC 5322 allows multiple; we don't, because
  every inbound we'll ever reply to has a single id and accepting more
  would only invite ambiguity.
* ``References`` is the inbound's ``References`` (if present) with the
  inbound's ``Message-ID`` appended. If the inbound had no
  ``References`` (it was the start of the thread), we initialise it to
  the inbound ``Message-ID`` alone. This matches what Gmail/Outlook
  produce when a human hits Reply.
* The reply gets a freshly-generated RFC 5322 ``Message-ID`` of our
  own (UUID4 @ ``CRM_MESSAGE_ID_DOMAIN``) so downstream replies — if
  the customer keeps replying — chain correctly back through us.
"""

from __future__ import annotations

import base64
import logging
import os
import sys
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol

logger = logging.getLogger(__name__)

__all__ = [
    "GmailSendClient",
    "InboundContext",
    "OutboundReply",
    "SentReply",
    "GmailOutboundSender",
    "GoogleApiSendClient",
    "InMemoryGmailSendClient",
    "build_reply_mime",
    "CRM_MESSAGE_ID_DOMAIN",
]


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Domain used for the right-hand side of the Message-ID we mint for
# replies. Operationally this should match the support mailbox domain
# so DKIM/DMARC alignment isn't broken; overridable via env so the
# CRM_MESSAGE_ID_DOMAIN can be flipped per environment without a
# redeploy of code.
CRM_MESSAGE_ID_DOMAIN = os.environ.get(
    "CRM_MESSAGE_ID_DOMAIN", "support.crm.invalid"
)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InboundContext:
    """The parts of the inbound message the threading logic depends on.

    Captured at parse time by the Pub/Sub handler (T046) and handed to
    this module verbatim. Frozen because a single inbound spawns at
    most one outbound reply — mutating it would be a bug.
    """

    thread_id: str
    """Gmail server-side thread id (from ``users.messages.get``)."""

    message_id: str
    """RFC 5322 ``Message-ID`` of the inbound, angle-brackets included."""

    references: tuple[str, ...] = ()
    """Existing ``References`` chain on the inbound, in order."""

    subject: str = ""
    """Inbound subject; we prepend ``Re: `` if not already present."""


@dataclass(frozen=True)
class OutboundReply:
    """The agent-authored reply, before threading is applied."""

    to: str
    body_text: str
    from_addr: str
    cc: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SentReply:
    """What the Gmail API returns after a successful send."""

    message_id_header: str
    """The RFC 5322 Message-ID we minted and used in the MIME headers."""

    gmail_message_id: str
    """Gmail server-side id of the sent message (resp['id'])."""

    thread_id: str
    """Gmail server-side thread id of the sent message — must equal
    the inbound's ``thread_id`` for threading to be preserved."""


# ---------------------------------------------------------------------------
# Protocol — the only Gmail send seam
# ---------------------------------------------------------------------------


class GmailSendClient(Protocol):
    """Async send seam.

    Production impl wraps ``googleapiclient.discovery.build('gmail',
    'v1').users().messages().send()``; test impl captures the call.

    The contract is intentionally narrow: pass an already-encoded raw
    MIME blob plus the threadId, get back the API response dict. Every
    bit of business logic — headers, base64url encoding, threadId
    plumbing — sits in ``GmailOutboundSender`` so the unit tests cover
    it without needing a Google fake.
    """

    async def send(
        self,
        *,
        user_id: str,
        raw_mime_b64url: str,
        thread_id: str,
    ) -> dict:
        ...


# ---------------------------------------------------------------------------
# MIME construction — the part that has to be exactly right
# ---------------------------------------------------------------------------


def _normalize_message_id(message_id: str) -> str:
    """Ensure the Message-ID is angle-bracketed.

    Gmail's API hands back the id without brackets in some code paths
    and with them in others. ``In-Reply-To`` / ``References`` MUST be
    angle-bracketed per RFC 5322, and a customer's mail client doing
    strict matching against an unbracketed value will silently fail to
    thread. So we normalize on the way in, once.
    """

    s = message_id.strip()
    if not s:
        raise ValueError("Message-ID is empty — cannot thread reply")
    if s.startswith("<") and s.endswith(">"):
        return s
    return f"<{s}>"


def _mint_message_id() -> str:
    """Generate a fresh RFC 5322 Message-ID for the outbound reply.

    Domain is configurable via ``CRM_MESSAGE_ID_DOMAIN`` so production,
    staging, and the chaos test environment each emit distinguishable
    ids — useful when debugging a bounced thread.
    """

    return f"<{uuid.uuid4().hex}@{CRM_MESSAGE_ID_DOMAIN}>"


def _reply_subject(inbound_subject: str) -> str:
    """Prepend ``Re: `` unless the inbound already has it (any case)."""

    s = inbound_subject.strip()
    if not s:
        return "Re:"
    lower = s.lower()
    if lower.startswith("re:") or lower.startswith("re :"):
        return s
    return f"Re: {s}"


def build_reply_mime(
    *,
    inbound: InboundContext,
    reply: OutboundReply,
    minted_message_id: str | None = None,
) -> tuple[EmailMessage, str]:
    """Build the MIME message for the reply with threading headers set.

    Returns the ``EmailMessage`` and the ``Message-ID`` we used so the
    caller can record it for traceability (and so tests can assert on
    it without re-parsing the MIME).

    Caller can pass ``minted_message_id`` for deterministic test
    output; otherwise we mint a fresh one.
    """

    inbound_msg_id = _normalize_message_id(inbound.message_id)

    # References chain: inbound's existing References (if any) + the
    # inbound's own Message-ID. This matches RFC 5322 §3.6.4 and what
    # Gmail produces when a human clicks Reply.
    refs: list[str] = []
    for r in inbound.references:
        refs.append(_normalize_message_id(r))
    if inbound_msg_id not in refs:
        refs.append(inbound_msg_id)

    out_msg_id = minted_message_id or _mint_message_id()

    msg = EmailMessage()
    msg["From"] = reply.from_addr
    msg["To"] = reply.to
    if reply.cc:
        msg["Cc"] = ", ".join(reply.cc)
    msg["Subject"] = _reply_subject(inbound.subject)
    msg["Message-ID"] = out_msg_id
    msg["In-Reply-To"] = inbound_msg_id
    msg["References"] = " ".join(refs)
    msg.set_content(reply.body_text)

    return msg, out_msg_id


# ---------------------------------------------------------------------------
# Sender — the orchestrator
# ---------------------------------------------------------------------------


class GmailOutboundSender:
    """Build + send a threaded reply via the injected ``GmailSendClient``.

    Why a class, not a free function: the same sender instance is
    reused per request from the response-agent worker, so we cache
    the user_id (the mailbox owner) and the GmailSendClient binding
    once at construction time. Stateless across calls otherwise.
    """

    def __init__(
        self,
        *,
        send_client: GmailSendClient,
        user_id: str = "me",
    ) -> None:
        self._send = send_client
        self._user_id = user_id

    async def send_reply(
        self,
        *,
        inbound: InboundContext,
        reply: OutboundReply,
        minted_message_id: str | None = None,
    ) -> SentReply:
        msg, out_msg_id = build_reply_mime(
            inbound=inbound,
            reply=reply,
            minted_message_id=minted_message_id,
        )
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

        resp = await self._send.send(
            user_id=self._user_id,
            raw_mime_b64url=raw,
            thread_id=inbound.thread_id,
        )

        # Gmail responds with at minimum {id, threadId}. If the server
        # silently lands the reply in a different thread (e.g. because
        # the threadId we sent didn't match any existing thread), we
        # MUST notice — landing in a fresh thread is exactly the bug
        # this module exists to prevent.
        returned_thread_id = str(resp.get("threadId", ""))
        if returned_thread_id and returned_thread_id != inbound.thread_id:
            logger.error(
                "gmail send returned a different threadId than requested",
                extra={
                    "event": "gmail.outbound.thread_mismatch",
                    "expected_thread_id": inbound.thread_id,
                    "returned_thread_id": returned_thread_id,
                    "out_message_id": out_msg_id,
                },
            )
            raise RuntimeError(
                "Gmail send returned a different threadId — refusing to "
                "claim success when threading was lost"
            )

        sent = SentReply(
            message_id_header=out_msg_id,
            gmail_message_id=str(resp.get("id", "")),
            thread_id=returned_thread_id or inbound.thread_id,
        )
        logger.info(
            "gmail outbound reply sent",
            extra={
                "event": "gmail.outbound.sent",
                "thread_id": sent.thread_id,
                "in_reply_to": _normalize_message_id(inbound.message_id),
                "out_message_id": out_msg_id,
                "gmail_message_id": sent.gmail_message_id,
            },
        )
        return sent


# ---------------------------------------------------------------------------
# Production send client — operator-gated (live Gmail API)
# ---------------------------------------------------------------------------


class GoogleApiSendClient:
    """Real ``googleapiclient``-backed send client.

    OPERATOR-GATED: every call hits the live Gmail API. Unit tests MUST
    use ``InMemoryGmailSendClient`` instead. The ``googleapiclient``
    import is lazy so this module remains importable in CI without
    Google deps installed.

    The ``credentials`` argument is whatever ``GmailOAuth.get_credentials()``
    returns (T045) — kept loosely typed here to avoid pulling
    google.oauth2 into the import graph.
    """

    def __init__(self, credentials) -> None:
        self._credentials = credentials
        self._service = None  # built lazily on first send

    def _build_service(self):  # pragma: no cover - exercised only in live smoke
        from googleapiclient.discovery import build  # type: ignore

        return build(
            "gmail",
            "v1",
            credentials=self._credentials,
            cache_discovery=False,
        )

    async def send(
        self,
        *,
        user_id: str,
        raw_mime_b64url: str,
        thread_id: str,
    ) -> dict:  # pragma: no cover - live API path
        # googleapiclient is sync; run in a thread so we don't block
        # the asyncio loop. asyncio.to_thread is stdlib since 3.9.
        import asyncio

        if self._service is None:
            self._service = self._build_service()
        body = {"raw": raw_mime_b64url, "threadId": thread_id}

        def _do_send():
            return (
                self._service.users()
                .messages()
                .send(userId=user_id, body=body)
                .execute()
            )

        return await asyncio.to_thread(_do_send)


# ---------------------------------------------------------------------------
# Test double — used by unit tests AND any chaos run that doesn't want
# to hit Google
# ---------------------------------------------------------------------------


class InMemoryGmailSendClient:
    """Captures send() calls and returns a synthesised Gmail response.

    Default behaviour echoes the requested ``thread_id`` back so the
    happy-path test sees threading preserved. Override ``response_for``
    to simulate the server landing the reply in a different thread.
    """

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self._next_id = 1

    async def send(
        self,
        *,
        user_id: str,
        raw_mime_b64url: str,
        thread_id: str,
    ) -> dict:
        gmail_id = f"sent-{self._next_id}"
        self._next_id += 1
        record = {
            "user_id": user_id,
            "raw_mime_b64url": raw_mime_b64url,
            "thread_id": thread_id,
            "id": gmail_id,
            "threadId": thread_id,
        }
        self.sent.append(record)
        return {"id": gmail_id, "threadId": thread_id, "labelIds": ["SENT"]}


# ---------------------------------------------------------------------------
# CLI — operator smoke test (live API)
# ---------------------------------------------------------------------------


def _cli_smoke(argv: list[str]) -> int:  # pragma: no cover
    """``python -m services.gmail_integration.outbound smoke``.

    Sends a canned reply against a real sandbox thread the operator
    seeded ahead of time. Operator-gated; never invoked from CI.
    """

    import argparse
    import asyncio

    parser = argparse.ArgumentParser(prog="gmail-outbound smoke")
    parser.add_argument("--thread-id", required=True)
    parser.add_argument("--in-reply-to", required=True, help="inbound Message-ID")
    parser.add_argument("--to", required=True)
    parser.add_argument("--from", dest="from_addr", required=True)
    parser.add_argument("--subject", default="smoke test")
    parser.add_argument("--body", default="This is an automated CRM smoke test.")
    args = parser.parse_args(argv)

    from .oauth import GmailOAuth, EnvRefreshTokenStore, OAuthClientConfig

    oauth = GmailOAuth(
        client_config=OAuthClientConfig.from_env(),
        token_store=EnvRefreshTokenStore(),
    )
    creds = oauth.get_credentials()

    sender = GmailOutboundSender(send_client=GoogleApiSendClient(creds))
    inbound = InboundContext(
        thread_id=args.thread_id,
        message_id=args.in_reply_to,
        references=(),
        subject=args.subject,
    )
    reply = OutboundReply(
        to=args.to, body_text=args.body, from_addr=args.from_addr
    )
    sent = asyncio.run(
        sender.send_reply(inbound=inbound, reply=reply)
    )
    print(
        f"sent gmail_message_id={sent.gmail_message_id} "
        f"thread_id={sent.thread_id} message_id={sent.message_id_header}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    if len(sys.argv) < 2 or sys.argv[1] != "smoke":
        print("usage: python -m services.gmail_integration.outbound smoke ...")
        sys.exit(64)
    sys.exit(_cli_smoke(sys.argv[2:]))
