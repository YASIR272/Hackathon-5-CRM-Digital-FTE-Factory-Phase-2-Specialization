"""SIGHUP-driven secret reload for gmail-integration (T051).

Phase 3, Sub-phase 4 — Gmail Channel.

Why
---
The ExternalSecret defined in
``deployments/k8s/secrets/20-externalsecret-gmail.yaml`` rotates every
15 minutes against AWS Secrets Manager. When a rotation lands, the
External Secrets Operator updates the rendered Kubernetes Secret
``gmail-integration-secrets`` in-place. If the pod consumed those
values via ``envFrom`` only, the new values would never reach the
running process — env vars are baked at exec time and a pod restart
would be required. That is unacceptable for the Gmail OAuth refresh
token, which we want to be able to rotate **without** a 30-second
silent window in the inbound channel while a new pod boots.

The standard fix is two-pronged:

1. Kubernetes side — project the Secret as a **file mount** (see the
   ``deployment.yaml`` change for T051). The kubelet rewrites the
   projected files atomically (symlink swap) when the Secret object
   updates, with no truncation gap, so a reader is guaranteed to see
   either the old contents or the new contents — never a partial
   write.

2. Process side — on ``SIGHUP``, re-read the projected files and swap
   the in-process token store. The signal source can be either:
   * the External Secrets Operator's reloader sidecar, or
   * a tiny inotify watcher on the projected directory, or
   * an operator running ``kubectl exec ... -- kill -HUP 1`` after a
     manual rotation.

This module is the **process-side** half of that contract. It is
deliberately stdlib-only (no inotify, no third-party reloaders) so the
unit tests run anywhere and the failure surface is small.

Public API
----------
* ``FileBackedRefreshTokenStore`` — drop-in replacement for
  ``EnvRefreshTokenStore`` that reads the token from a file path on
  every ``load()`` instead of caching ``os.environ`` at process start.
* ``SecretReloader`` — registers the SIGHUP handler, owns the list of
  reload callbacks, and emits a single canonical structured log line
  ``event="gmail.oauth.token_rotated"`` when the token actually
  changes.

Both are async-safe: the SIGHUP handler is installed via
``loop.add_signal_handler`` on POSIX (with a Windows fallback that
no-ops the registration so unit tests still run on Windows runners).
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import threading
from pathlib import Path
from typing import Callable, Iterable

from .oauth import RefreshTokenStore

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Default mount point for the projected gmail-integration Secret. Kept in
# sync with the ``volumeMounts.mountPath`` in
# ``deployments/k8s/base/gmail-integration/deployment.yaml``.
DEFAULT_SECRET_MOUNT = Path("/var/run/secrets/gmail-integration")

# File names inside the mount; one file per ``data.secretKey`` entry on
# the ExternalSecret.
FILE_REFRESH_TOKEN = "GMAIL_OAUTH_REFRESH_TOKEN"
FILE_CLIENT_ID = "GMAIL_OAUTH_CLIENT_ID"
FILE_CLIENT_SECRET = "GMAIL_OAUTH_CLIENT_SECRET"
FILE_PUBSUB_SA_JSON = "PUBSUB_SERVICE_ACCOUNT_JSON"


# ---------------------------------------------------------------------------
# File-backed refresh-token store
# ---------------------------------------------------------------------------


class FileBackedRefreshTokenStore:
    """Read the refresh token from a projected Secret file every load().

    Unlike ``EnvRefreshTokenStore``, this never caches the value — each
    ``load()`` call re-reads the file. The kubelet's atomic symlink
    swap means the read is always either the previous full contents or
    the new full contents; partial reads are not possible. ``save()``
    is intentionally a no-op (rotations happen in AWS Secrets Manager;
    the ExternalSecret reconciles them down).
    """

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> str | None:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        token = raw.strip()
        return token or None

    def save(self, refresh_token: str) -> None:  # pragma: no cover
        logger.warning(
            "FileBackedRefreshTokenStore.save() is a no-op; rotate the "
            "secret in AWS Secrets Manager and let the ExternalSecret "
            "reconcile.",
            extra={"event": "gmail.oauth.save_ignored", "path": str(self._path)},
        )


# ---------------------------------------------------------------------------
# Reloader
# ---------------------------------------------------------------------------


ReloadCallback = Callable[[], None]


class SecretReloader:
    """Owns the SIGHUP handler and the list of post-reload callbacks.

    The reloader is created once at service startup. ``register()`` is
    called by every component that holds derived state (e.g. a Gmail
    API client built from the credentials object); on SIGHUP, the
    reloader walks the registered callbacks in registration order so
    each subscriber rebuilds its derived state from the fresh token.

    Token-change detection
    ----------------------
    Each reload reads the *current* token from the underlying
    ``RefreshTokenStore``. If the value is unchanged, the reload short-
    circuits (no callbacks invoked, ``no_change=True`` log line). If
    the value changed, the canonical ``event="gmail.oauth.token_rotated"``
    line fires once and the callbacks run.
    """

    def __init__(self, store: RefreshTokenStore) -> None:
        self._store = store
        self._lock = threading.Lock()
        self._last_token: str | None = store.load()
        self._callbacks: list[ReloadCallback] = []
        self._signal_installed = False

    # --- registration -----------------------------------------------------

    def register(self, callback: ReloadCallback) -> None:
        """Add a callback to invoke after a successful token rotation."""

        with self._lock:
            self._callbacks.append(callback)

    @property
    def callback_count(self) -> int:
        return len(self._callbacks)

    @property
    def last_known_token(self) -> str | None:
        return self._last_token

    # --- core reload ------------------------------------------------------

    def reload(self) -> bool:
        """Re-read the store; on change, fire callbacks. Return True iff changed."""

        current = self._store.load()
        with self._lock:
            previous = self._last_token
            if current == previous:
                logger.debug(
                    "gmail oauth reload: no change",
                    extra={"event": "gmail.oauth.reload_no_change"},
                )
                return False
            self._last_token = current
            callbacks = list(self._callbacks)

        logger.info(
            "gmail oauth refresh token rotated",
            extra={
                "event": "gmail.oauth.token_rotated",
                "had_previous": previous is not None,
                "has_current": current is not None,
                "callbacks": len(callbacks),
            },
        )
        for cb in callbacks:
            try:
                cb()
            except Exception as exc:  # noqa: BLE001 — never let a callback kill the handler
                logger.exception(
                    "gmail oauth reload callback failed",
                    extra={
                        "event": "gmail.oauth.reload_callback_failed",
                        "error": str(exc),
                    },
                )
        return True

    # --- signal wiring ----------------------------------------------------

    def install_signal_handler(self, loop: asyncio.AbstractEventLoop | None = None) -> bool:
        """Wire SIGHUP → ``reload()``. Return True iff handler installed.

        On Windows (no SIGHUP), this is a no-op that returns False so
        callers can log and fall through to alternative trigger paths
        (e.g. a small HTTP admin endpoint). Idempotent: calling twice
        does not double-register.
        """

        if self._signal_installed:
            return True

        sighup = getattr(signal, "SIGHUP", None)
        if sighup is None:
            logger.warning(
                "SIGHUP not available on this platform; reload must be "
                "triggered out-of-band",
                extra={"event": "gmail.oauth.sighup_unavailable"},
            )
            return False

        if loop is None:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None

        if loop is not None:
            try:
                loop.add_signal_handler(sighup, self.reload)
                self._signal_installed = True
                logger.info(
                    "SIGHUP handler installed for gmail oauth reload",
                    extra={"event": "gmail.oauth.sighup_installed", "via": "asyncio"},
                )
                return True
            except (NotImplementedError, RuntimeError):
                # Fall through to plain signal.signal below.
                pass

        try:
            signal.signal(sighup, lambda *_a: self.reload())
        except (ValueError, OSError) as exc:
            logger.warning(
                "could not install SIGHUP handler",
                extra={"event": "gmail.oauth.sighup_install_failed", "error": str(exc)},
            )
            return False

        self._signal_installed = True
        logger.info(
            "SIGHUP handler installed for gmail oauth reload",
            extra={"event": "gmail.oauth.sighup_installed", "via": "signal.signal"},
        )
        return True


# ---------------------------------------------------------------------------
# Convenience: build a reloader from a mount directory
# ---------------------------------------------------------------------------


def reloader_from_mount(
    mount: Path | str = DEFAULT_SECRET_MOUNT,
    *,
    extra_callbacks: Iterable[ReloadCallback] = (),
) -> SecretReloader:
    """Construct a ``SecretReloader`` over a projected-Secret mount.

    The refresh-token file under ``mount`` is the canonical source of
    truth; client_id / client_secret / pubsub-sa JSON are read on
    demand from sibling files under the same mount but do not
    participate in the change-detection loop (they rotate far less
    often and any consumer that needs them re-reads ``os.environ`` or
    the file at use time).
    """

    store = FileBackedRefreshTokenStore(Path(mount) / FILE_REFRESH_TOKEN)
    reloader = SecretReloader(store=store)
    for cb in extra_callbacks:
        reloader.register(cb)
    return reloader


# ---------------------------------------------------------------------------
# Optional: pull a single non-token field directly from the mount.
#
# Used by callers that need PUBSUB_SERVICE_ACCOUNT_JSON or the OAuth
# client_id / client_secret without going through env vars (so a future
# rotation of those values is also picked up at next read).
# ---------------------------------------------------------------------------


def read_mounted_field(name: str, mount: Path | str = DEFAULT_SECRET_MOUNT) -> str | None:
    """Return the trimmed contents of ``<mount>/<name>`` or None."""

    path = Path(mount) / name
    try:
        value = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        # Fall back to env so existing envFrom-driven deployments keep
        # working even before the volumeMount lands.
        return os.environ.get(name) or None
    return value or None
