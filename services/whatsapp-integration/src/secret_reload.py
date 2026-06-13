"""SIGHUP-driven Twilio auth-token reload for whatsapp-integration (T061).

Phase 3, Sub-phase 5 — WhatsApp Channel.

Why
---
The ExternalSecret defined in
``deployments/k8s/secrets/whatsapp-integration-externalsecret.yaml``
rotates against AWS Secrets Manager every 15 minutes. When a rotation
lands, the External Secrets Operator updates the rendered Kubernetes
Secret ``whatsapp-integration-secrets`` in place. If the pod consumed
that value via ``envFrom`` only, the new auth token would never reach
the running ``TwilioSignatureValidator`` — env vars are baked at
``exec`` time and a pod restart would be required. That is unacceptable
because a stale auth token forces ``403`` on every inbound webhook,
and Twilio does **not** retry 4xx — every customer message that lands
during the silent window is permanently dropped.

The standard fix is two-pronged:

1. Kubernetes side — project the Secret as a **file mount** (see the
   T061 ExternalSecret manifest). The kubelet rewrites the projected
   files atomically (symlink swap), so a reader is guaranteed to see
   either the old contents or the new contents — never a partial
   write.

2. Process side — on ``SIGHUP``, re-read the projected files and
   rebuild the in-process :class:`TwilioSignatureValidator` with the
   fresh token (and, during a cutover window, the previous token).
   The signal source can be either:
   * the External Secrets Operator's reloader sidecar, or
   * a tiny inotify watcher on the projected directory, or
   * an operator running ``kubectl exec ... -- kill -HUP 1`` after a
     manual rotation.

This module is the **process-side** half of that contract. It is
deliberately stdlib-only (no inotify, no third-party reloaders) so the
unit tests run anywhere (including the Windows CI runner — see
``install_signal_handler``'s graceful no-op below) and the failure
surface stays small.

Public API
----------
* :class:`FileBackedAuthTokenStore` — re-reads ``TWILIO_AUTH_TOKEN``
  (and optionally ``TWILIO_PREVIOUS_AUTH_TOKEN``) from a projected
  Secret directory on every :meth:`load`. No caching.
* :class:`SecretReloader` — registers the SIGHUP handler, owns the
  list of post-reload callbacks, emits a single canonical structured
  log line ``event="whatsapp.signature.token_rotated"`` when the
  primary token actually changes, and short-circuits with
  ``event="whatsapp.signature.reload_no_change"`` otherwise.
* :func:`reloader_from_mount` — convenience builder that wires a
  reloader against the conventional mount path.
* :func:`read_mounted_field` — pull a single non-token field
  (e.g. ``TWILIO_ACCOUNT_SID``) from the mount with an env-var
  fallback.

House-style notes (mirrors gmail-integration T051)
--------------------------------------------------
* Async-safe: the SIGHUP handler is installed via
  :meth:`asyncio.AbstractEventLoop.add_signal_handler` on POSIX with
  a fallback to plain :func:`signal.signal` and a final no-op on
  Windows so CI suites don't blow up.
* Token-change detection compares the **primary** token only. The
  previous token rotates in/out as a free-floating cutover slot and
  is not authoritative for the change-detection loop.
* Callback failures never kill the handler; each is logged with
  ``event="whatsapp.signature.reload_callback_failed"`` and the next
  callback runs.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Protocol

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Default mount point for the projected whatsapp-integration Secret.
# Kept in sync with the ``volumeMounts.mountPath`` the deployment will
# wire up alongside this module.
DEFAULT_SECRET_MOUNT = Path("/var/run/secrets/whatsapp-integration")

# File names inside the mount; one file per ``data.secretKey`` entry on
# the ExternalSecret.
FILE_AUTH_TOKEN = "TWILIO_AUTH_TOKEN"
FILE_PREVIOUS_AUTH_TOKEN = "TWILIO_PREVIOUS_AUTH_TOKEN"
FILE_ACCOUNT_SID = "TWILIO_ACCOUNT_SID"


# ---------------------------------------------------------------------------
# Token snapshot
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AuthTokenSnapshot:
    """A point-in-time read of the projected Twilio auth-token files.

    ``primary`` is the active auth token used for every signature
    check. ``previous`` is populated only during a rotation window and
    is forwarded to :class:`TwilioSignatureValidator` as the
    ``previous_auth_token=`` fast-path so requests signed with the
    old token still validate while the Twilio console flips over.
    """

    primary: str | None
    previous: str | None = None

    def __repr__(self) -> str:  # never leak token material via repr
        return (
            "AuthTokenSnapshot(primary=<redacted>, "
            f"previous={'<redacted>' if self.previous else None})"
        )


# ---------------------------------------------------------------------------
# Auth-token store protocol + file-backed implementation
# ---------------------------------------------------------------------------


class AuthTokenStore(Protocol):
    """Anything that can return a current snapshot of the auth tokens."""

    def load(self) -> AuthTokenSnapshot: ...


class FileBackedAuthTokenStore:
    """Read the Twilio auth tokens from a projected Secret mount.

    Unlike an env-var-backed store, this never caches — every
    :meth:`load` re-reads the underlying file. The kubelet's atomic
    symlink swap means the read is always either the previous full
    contents or the new full contents; partial reads are not possible.
    """

    def __init__(
        self,
        mount: Path | str = DEFAULT_SECRET_MOUNT,
        *,
        primary_filename: str = FILE_AUTH_TOKEN,
        previous_filename: str = FILE_PREVIOUS_AUTH_TOKEN,
    ) -> None:
        self._mount = Path(mount)
        self._primary_name = primary_filename
        self._previous_name = previous_filename

    @property
    def mount(self) -> Path:
        return self._mount

    def load(self) -> AuthTokenSnapshot:
        return AuthTokenSnapshot(
            primary=_read_trimmed(self._mount / self._primary_name),
            previous=_read_trimmed(self._mount / self._previous_name),
        )


def _read_trimmed(path: Path) -> str | None:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    value = raw.strip()
    return value or None


# ---------------------------------------------------------------------------
# Reloader
# ---------------------------------------------------------------------------


ReloadCallback = Callable[[AuthTokenSnapshot], None]


class SecretReloader:
    """Owns the SIGHUP handler and the list of post-reload callbacks.

    The reloader is created once at service startup. Each component
    that holds derived state (the live :class:`TwilioSignatureValidator`,
    any cached outbound REST clients, etc.) calls :meth:`register` so
    that on a real rotation it can rebuild against the fresh snapshot.

    Token-change detection
    ----------------------
    Each :meth:`reload` reads the *current* snapshot from the
    underlying store. If the **primary** token is unchanged, the
    reload short-circuits — the previous-token slot is not
    authoritative for change detection because it can flip in and out
    during a single rotation window without any meaningful state
    change for the receiver.
    """

    def __init__(self, store: AuthTokenStore) -> None:
        self._store = store
        self._lock = threading.Lock()
        self._last: AuthTokenSnapshot = store.load()
        self._callbacks: list[ReloadCallback] = []
        self._signal_installed = False

    # --- registration -----------------------------------------------------

    def register(self, callback: ReloadCallback) -> None:
        """Add a callback to invoke after a successful token rotation.

        Callbacks receive the freshly-loaded :class:`AuthTokenSnapshot`
        so they can rebuild their derived state without re-reading
        the store themselves.
        """

        with self._lock:
            self._callbacks.append(callback)

    @property
    def callback_count(self) -> int:
        return len(self._callbacks)

    @property
    def last_known(self) -> AuthTokenSnapshot:
        return self._last

    # --- core reload ------------------------------------------------------

    def reload(self) -> bool:
        """Re-read the store; on primary-token change, fire callbacks.

        Returns ``True`` iff the primary token actually changed.
        """

        current = self._store.load()
        with self._lock:
            previous = self._last
            if current.primary == previous.primary:
                logger.debug(
                    "whatsapp signature reload: no change",
                    extra={"event": "whatsapp.signature.reload_no_change"},
                )
                # Even when the primary is unchanged, refresh the
                # cached snapshot so a subsequent change in the
                # *previous* slot (a rotation cutover ending) is
                # observed at the next reload.
                self._last = current
                return False
            self._last = current
            callbacks = list(self._callbacks)

        logger.info(
            "twilio auth token rotated",
            extra={
                "event": "whatsapp.signature.token_rotated",
                "had_previous_primary": previous.primary is not None,
                "has_current_primary": current.primary is not None,
                "has_previous_slot": current.previous is not None,
                "callbacks": len(callbacks),
            },
        )
        for cb in callbacks:
            try:
                cb(current)
            except Exception as exc:  # noqa: BLE001 — never let a callback kill the handler
                logger.exception(
                    "whatsapp signature reload callback failed",
                    extra={
                        "event": "whatsapp.signature.reload_callback_failed",
                        "error": str(exc),
                    },
                )
        return True

    # --- signal wiring ----------------------------------------------------

    def install_signal_handler(self, loop: asyncio.AbstractEventLoop | None = None) -> bool:
        """Wire SIGHUP → :meth:`reload`. Return ``True`` iff installed.

        On Windows (no SIGHUP), this is a no-op that returns ``False``
        so callers can log and fall through to alternative trigger
        paths (e.g. a small HTTP admin endpoint). Idempotent: calling
        twice does not double-register.
        """

        if self._signal_installed:
            return True

        sighup = getattr(signal, "SIGHUP", None)
        if sighup is None:
            logger.warning(
                "SIGHUP not available on this platform; reload must be "
                "triggered out-of-band",
                extra={"event": "whatsapp.signature.sighup_unavailable"},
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
                    "SIGHUP handler installed for whatsapp signature reload",
                    extra={
                        "event": "whatsapp.signature.sighup_installed",
                        "via": "asyncio",
                    },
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
                extra={
                    "event": "whatsapp.signature.sighup_install_failed",
                    "error": str(exc),
                },
            )
            return False

        self._signal_installed = True
        logger.info(
            "SIGHUP handler installed for whatsapp signature reload",
            extra={
                "event": "whatsapp.signature.sighup_installed",
                "via": "signal.signal",
            },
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
    """Construct a :class:`SecretReloader` over a projected-Secret mount.

    The Twilio auth-token files under ``mount`` are the canonical
    source of truth. ``TWILIO_ACCOUNT_SID`` is read on demand from a
    sibling file under the same mount via :func:`read_mounted_field`
    but does not participate in the change-detection loop because
    rotating it is a far rarer operation that happens on a different
    cadence (and Twilio does not currently support seamless SID
    rotation anyway).
    """

    store = FileBackedAuthTokenStore(Path(mount))
    reloader = SecretReloader(store=store)
    for cb in extra_callbacks:
        reloader.register(cb)
    return reloader


# ---------------------------------------------------------------------------
# Optional: pull a single non-token field directly from the mount.
#
# Used by callers that need TWILIO_ACCOUNT_SID without going through
# env vars (so a future rotation of that value is also picked up at
# next read).
# ---------------------------------------------------------------------------


def read_mounted_field(name: str, mount: Path | str = DEFAULT_SECRET_MOUNT) -> str | None:
    """Return the trimmed contents of ``<mount>/<name>`` or ``None``.

    Falls back to ``os.environ[name]`` when the file is missing so
    existing envFrom-driven deployments keep working before the
    volumeMount lands.
    """

    path = Path(mount) / name
    try:
        value = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return os.environ.get(name) or None
    return value or None


__all__ = [
    "DEFAULT_SECRET_MOUNT",
    "FILE_AUTH_TOKEN",
    "FILE_PREVIOUS_AUTH_TOKEN",
    "FILE_ACCOUNT_SID",
    "AuthTokenSnapshot",
    "AuthTokenStore",
    "FileBackedAuthTokenStore",
    "SecretReloader",
    "ReloadCallback",
    "reloader_from_mount",
    "read_mounted_field",
]
