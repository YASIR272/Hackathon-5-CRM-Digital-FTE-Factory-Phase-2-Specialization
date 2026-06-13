"""Gmail watch() renewer (T047) — runs as a CronJob every 6 days.

Phase 3, Sub-phase 4 — Gmail Channel.

Why a renewer?
--------------
Gmail's ``users.watch`` registration expires after 7 days. If the
registration lapses, the Pub/Sub topic stops receiving change
notifications and the entire inbound email channel goes silent — a
silent failure mode that is invisible to the consumer-side dashboards
because **no messages** look exactly like **no traffic**.

We renew **every 6 days** so the renewal lands one full day before the
expiry, leaving room for one missed run (e.g. the cluster was down
for an upgrade) before the channel actually breaks. The CronJob
schedule string ``17 4 */6 * *`` fires at 04:17 UTC on the 1st, 7th,
13th, 19th, 25th, and 31st of each month — close enough to "every 6
days" for the operational guarantee, with the off-zero minute deliberate
(see ScheduleWakeup guidance).

Idempotency
-----------
``users.watch`` is naturally idempotent against the same topic name
+ label filter — calling it again simply replaces the existing
registration with a fresh 7-day expiration. So if the CronJob fires
twice (e.g. a manual `kubectl create job --from=cronjob/...` on top of
the scheduled run), the only effect is two structured log lines and
two slightly different ``historyId`` checkpoints — no double-delivery,
no orphaned watches.

Acceptance gate (T047)
----------------------
* Manual trigger renews the watch() and logs a renewal event.
  ⇒ ``main()`` calls ``renew_watch()`` which always emits exactly one
    structured log line with ``event="gmail.watch.renewed"``.
* CronJob schedule shows next-run ≤ 6 days out.
  ⇒ ``cronjob.yaml`` uses schedule ``17 4 */6 * *`` and
    ``concurrencyPolicy: Forbid`` so a long-running renewal never
    stacks against itself.
"""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ENV_MAILBOX = "GMAIL_MAILBOX"
ENV_PUBSUB_TOPIC = "GMAIL_PUBSUB_TOPIC"
ENV_LABEL_IDS = "GMAIL_LABEL_IDS"  # comma-separated; empty → INBOX
DEFAULT_LABEL_IDS = ("INBOX",)


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------


class GmailUsersWatchClient(Protocol):
    """The narrow surface this module needs from the Gmail client."""

    def watch(self, *, mailbox: str, body: dict[str, Any]) -> dict[str, Any]:
        """Call ``users().watch(userId=mailbox, body=body).execute()``."""


class CredentialsProvider(Protocol):
    def get_credentials(self) -> Any:
        ...


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WatchRenewal:
    mailbox: str
    history_id: int
    expiration_ms: int
    topic: str
    label_ids: tuple[str, ...]


# ---------------------------------------------------------------------------
# Default Gmail client adapter (lazy import)
# ---------------------------------------------------------------------------


class _GmailApiClient:
    """Real implementation — wraps ``googleapiclient.discovery.build``."""

    def __init__(self, credentials: Any) -> None:
        from googleapiclient.discovery import build  # type: ignore

        self._service = build("gmail", "v1", credentials=credentials, cache_discovery=False)

    def watch(self, *, mailbox: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._service.users().watch(userId=mailbox, body=body).execute()


# ---------------------------------------------------------------------------
# Renewal entrypoint
# ---------------------------------------------------------------------------


def renew_watch(
    *,
    mailbox: str,
    topic: str,
    label_ids: tuple[str, ...] = DEFAULT_LABEL_IDS,
    client: GmailUsersWatchClient,
) -> WatchRenewal:
    """Re-register the Gmail watch and emit the renewal event log line.

    The Gmail API returns a body shaped like::

        {"historyId": "12345", "expiration": "1714579200000"}

    ``expiration`` is a Unix epoch in **milliseconds** (string).
    """

    body = {
        "topicName": topic,
        "labelIds": list(label_ids),
        "labelFilterAction": "include",
    }
    response = client.watch(mailbox=mailbox, body=body)
    history_id = int(response.get("historyId", 0))
    expiration_ms = int(response.get("expiration", 0))

    renewal = WatchRenewal(
        mailbox=mailbox,
        history_id=history_id,
        expiration_ms=expiration_ms,
        topic=topic,
        label_ids=label_ids,
    )

    logger.info(
        "gmail watch renewed",
        extra={
            "event": "gmail.watch.renewed",
            "mailbox": mailbox,
            "history_id": history_id,
            "expiration_ms": expiration_ms,
            "topic": topic,
            "label_ids": list(label_ids),
        },
    )
    return renewal


# ---------------------------------------------------------------------------
# CLI / CronJob entrypoint
# ---------------------------------------------------------------------------


def _parse_label_ids(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return DEFAULT_LABEL_IDS
    parts = tuple(s.strip() for s in raw.split(",") if s.strip())
    return parts or DEFAULT_LABEL_IDS


def _build_default_client() -> GmailUsersWatchClient:  # pragma: no cover - I/O
    # Local import keeps oauth.py optional at unit-test time.
    from .oauth import EnvRefreshTokenStore, GmailOAuth, OAuthClientConfig

    oauth_obj = GmailOAuth(OAuthClientConfig.from_env(), EnvRefreshTokenStore())
    return _GmailApiClient(oauth_obj.get_credentials())


def main(argv: list[str] | None = None) -> int:
    """CronJob entrypoint. Returns 0 on success, non-zero on failure."""

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
    )

    mailbox = os.environ.get(ENV_MAILBOX, "").strip()
    topic = os.environ.get(ENV_PUBSUB_TOPIC, "").strip()
    label_ids = _parse_label_ids(os.environ.get(ENV_LABEL_IDS))

    if not mailbox or not topic:
        logger.error(
            "missing required env",
            extra={
                "event": "gmail.watch.config_invalid",
                "mailbox_set": bool(mailbox),
                "topic_set": bool(topic),
            },
        )
        return 64

    try:
        client = _build_default_client()
        renew_watch(mailbox=mailbox, topic=topic, label_ids=label_ids, client=client)
    except Exception as exc:  # noqa: BLE001 — CronJob top-level
        logger.exception(
            "gmail watch renewal failed",
            extra={"event": "gmail.watch.renewal_failed", "error": str(exc)},
        )
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1:]))
