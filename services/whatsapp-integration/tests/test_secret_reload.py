"""Unit tests for ``services.whatsapp_integration.secret_reload`` (T061).

Acceptance contract
-------------------
T061 demands "rotation without restart verified" for the Twilio auth
token. That happens at the seam covered by this module:

* :class:`FileBackedAuthTokenStore` re-reads the projected files on
  every :meth:`load` (so a kubelet symlink swap is observed without
  any in-process state to invalidate), and
* :class:`SecretReloader` rebuilds derived state (the live
  :class:`TwilioSignatureValidator`) on SIGHUP, emitting the canonical
  ``event="whatsapp.signature.token_rotated"`` log line.

Together those pieces eliminate the pod-restart requirement. These
tests pin both halves of that contract end-to-end (file-rewrite ⇒
snapshot ⇒ callback fan-out ⇒ rebuild) plus the SIGHUP wire-up itself
on POSIX runners, with a graceful Windows skip on the SIGHUP-only
case.

The tests load the module via ``importlib`` from the source path
(matching the pattern used by ``test_signature.py``,
``test_outbound.py`` etc.) so the package layout is not coupled to
``services-foo-bar`` vs ``services_foo_bar`` import conventions.
"""

from __future__ import annotations

import importlib.util
import logging
import signal
import sys
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Module loader (mirrors test_signature.py / test_outbound.py).
# ---------------------------------------------------------------------------

_SRC = Path(__file__).resolve().parent.parent / "src" / "secret_reload.py"
_spec = importlib.util.spec_from_file_location("whatsapp_secret_reload", _SRC)
assert _spec and _spec.loader
secret_reload = importlib.util.module_from_spec(_spec)
sys.modules["whatsapp_secret_reload"] = secret_reload
_spec.loader.exec_module(secret_reload)


# ---------------------------------------------------------------------------
# AuthTokenSnapshot
# ---------------------------------------------------------------------------


def test_snapshot_repr_redacts_token_material():
    snap = secret_reload.AuthTokenSnapshot(primary="super-secret", previous="old-secret")
    text = repr(snap)
    assert "super-secret" not in text
    assert "old-secret" not in text
    assert "<redacted>" in text


def test_snapshot_repr_marks_absent_previous_as_none():
    snap = secret_reload.AuthTokenSnapshot(primary="t", previous=None)
    text = repr(snap)
    assert "previous=None" in text


def test_snapshot_is_frozen():
    snap = secret_reload.AuthTokenSnapshot(primary="t")
    with pytest.raises(Exception):  # FrozenInstanceError subclass of AttributeError
        snap.primary = "other"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# FileBackedAuthTokenStore
# ---------------------------------------------------------------------------


def test_file_backed_store_returns_none_when_neither_file_present(tmp_path: Path):
    store = secret_reload.FileBackedAuthTokenStore(tmp_path)
    snap = store.load()
    assert snap.primary is None
    assert snap.previous is None


def test_file_backed_store_reads_primary(tmp_path: Path):
    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("primary-tok\n", encoding="utf-8")
    store = secret_reload.FileBackedAuthTokenStore(tmp_path)
    snap = store.load()
    assert snap.primary == "primary-tok"
    assert snap.previous is None


def test_file_backed_store_reads_both_tokens(tmp_path: Path):
    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("new-tok\n", encoding="utf-8")
    (tmp_path / secret_reload.FILE_PREVIOUS_AUTH_TOKEN).write_text(
        "old-tok\n", encoding="utf-8"
    )
    store = secret_reload.FileBackedAuthTokenStore(tmp_path)
    snap = store.load()
    assert snap.primary == "new-tok"
    assert snap.previous == "old-tok"


def test_file_backed_store_strips_whitespace(tmp_path: Path):
    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("  abc-123  \n", encoding="utf-8")
    store = secret_reload.FileBackedAuthTokenStore(tmp_path)
    assert store.load().primary == "abc-123"


def test_file_backed_store_treats_empty_file_as_none(tmp_path: Path):
    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("   \n", encoding="utf-8")
    store = secret_reload.FileBackedAuthTokenStore(tmp_path)
    assert store.load().primary is None


def test_file_backed_store_picks_up_in_place_rewrite(tmp_path: Path):
    """The kubelet rewrites the projected file on Secret update; the
    store MUST observe the new value on the next load() — that is the
    whole point of T061's no-restart contract."""

    p = tmp_path / secret_reload.FILE_AUTH_TOKEN
    p.write_text("v1", encoding="utf-8")
    store = secret_reload.FileBackedAuthTokenStore(tmp_path)
    assert store.load().primary == "v1"

    p.write_text("v2", encoding="utf-8")
    assert store.load().primary == "v2"


def test_file_backed_store_observes_previous_slot_filling_and_emptying(tmp_path: Path):
    """The previous-token slot exists only during a rotation cutover.
    Filling it (start of cutover) and emptying it (end of cutover)
    must both be observed by the next load()."""

    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("primary", encoding="utf-8")
    store = secret_reload.FileBackedAuthTokenStore(tmp_path)
    assert store.load().previous is None

    prev_path = tmp_path / secret_reload.FILE_PREVIOUS_AUTH_TOKEN
    prev_path.write_text("prev", encoding="utf-8")
    assert store.load().previous == "prev"

    prev_path.unlink()
    assert store.load().previous is None


# ---------------------------------------------------------------------------
# SecretReloader: change detection + callback fan-out
# ---------------------------------------------------------------------------


class _MutableStore:
    """Minimal in-memory ``AuthTokenStore`` for unit tests."""

    def __init__(self, primary: str | None, previous: str | None = None) -> None:
        self.primary = primary
        self.previous = previous

    def load(self) -> "secret_reload.AuthTokenSnapshot":
        return secret_reload.AuthTokenSnapshot(
            primary=self.primary, previous=self.previous
        )


def test_reload_no_change_returns_false_and_skips_callbacks(caplog):
    store = _MutableStore("same")
    reloader = secret_reload.SecretReloader(store=store)
    fired = []
    reloader.register(lambda snap: fired.append(snap))

    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)
    assert reloader.reload() is False
    assert fired == []
    assert not [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "whatsapp.signature.token_rotated"
    ]


def test_reload_on_primary_change_fires_callbacks_and_logs_canonical_event(caplog):
    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)
    seen: list[secret_reload.AuthTokenSnapshot] = []
    reloader.register(lambda snap: seen.append(snap))
    reloader.register(lambda snap: seen.append(snap))

    store.primary = "v2"
    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)
    assert reloader.reload() is True
    assert len(seen) == 2
    assert all(s.primary == "v2" for s in seen)

    rotated = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "whatsapp.signature.token_rotated"
    ]
    assert len(rotated) == 1
    assert rotated[0].had_previous_primary is True
    assert rotated[0].has_current_primary is True
    assert rotated[0].callbacks == 2


def test_reload_callback_failure_does_not_break_other_callbacks(caplog):
    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)

    def boom(_snap) -> None:
        raise RuntimeError("kaboom")

    fired = []
    reloader.register(boom)
    reloader.register(lambda snap: fired.append(snap.primary))

    store.primary = "v2"
    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)
    assert reloader.reload() is True
    assert fired == ["v2"]
    failed = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "whatsapp.signature.reload_callback_failed"
    ]
    assert len(failed) == 1


def test_reload_advances_last_known_snapshot():
    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)
    assert reloader.last_known.primary == "v1"

    store.primary = "v2"
    reloader.reload()
    assert reloader.last_known.primary == "v2"

    # Second reload with no change is a no-op.
    assert reloader.reload() is False


def test_reload_previous_only_change_does_not_fire_callbacks(caplog):
    """Adding a previous-token cutover slot is NOT a primary-token
    rotation; callbacks should not fire, but the cached snapshot must
    still advance so the next reload sees the slot."""

    store = _MutableStore("primary", previous=None)
    reloader = secret_reload.SecretReloader(store=store)
    fired = []
    reloader.register(lambda snap: fired.append(snap))

    store.previous = "old-tok"
    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)
    assert reloader.reload() is False
    assert fired == []
    assert reloader.last_known.previous == "old-tok"


def test_reload_callback_receives_fresh_snapshot_with_previous_slot():
    """During a rotation cutover, callbacks rebuilding the
    TwilioSignatureValidator must see BOTH the new primary and the
    previous slot so dual-token validation works during the window."""

    store = _MutableStore("v1", previous=None)
    reloader = secret_reload.SecretReloader(store=store)
    seen: list[secret_reload.AuthTokenSnapshot] = []
    reloader.register(lambda snap: seen.append(snap))

    store.primary = "v2"
    store.previous = "v1"
    assert reloader.reload() is True
    assert seen[-1].primary == "v2"
    assert seen[-1].previous == "v1"


# ---------------------------------------------------------------------------
# SIGHUP wiring (POSIX) / no-op fallback (Windows)
# ---------------------------------------------------------------------------


def test_install_signal_handler_is_idempotent():
    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)
    first = reloader.install_signal_handler()
    second = reloader.install_signal_handler()
    if hasattr(signal, "SIGHUP"):
        assert first is True
        assert second is True
    else:
        assert first is False
        # Once unavailable, stays unavailable; never raises.
        assert second is False


def test_install_signal_handler_on_windows_logs_unavailable(monkeypatch, caplog):
    """Force the SIGHUP-missing branch even on POSIX so the Windows
    behaviour is exercised in CI."""

    monkeypatch.delattr(signal, "SIGHUP", raising=False)
    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)
    caplog.set_level(logging.WARNING, logger=secret_reload.logger.name)

    assert reloader.install_signal_handler() is False
    assert any(
        getattr(r, "event", None) == "whatsapp.signature.sighup_unavailable"
        for r in caplog.records
    )


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="SIGHUP only on POSIX")
def test_sighup_triggers_reload(caplog):
    """Send a real SIGHUP to the test process and confirm the handler
    rotates the in-process token."""

    import os

    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)
    fired: list[secret_reload.AuthTokenSnapshot] = []
    reloader.register(lambda snap: fired.append(snap))

    assert reloader.install_signal_handler() is True

    store.primary = "v2"
    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)

    os.kill(os.getpid(), signal.SIGHUP)
    # signal.signal handlers run synchronously on the next bytecode
    # boundary; a no-op statement is enough to flush.
    _ = 0

    rotated = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "whatsapp.signature.token_rotated"
    ]
    assert rotated, "SIGHUP should have driven a reload"
    assert fired and fired[-1].primary == "v2"


# ---------------------------------------------------------------------------
# reloader_from_mount + read_mounted_field
# ---------------------------------------------------------------------------


def test_reloader_from_mount_reads_token_file(tmp_path: Path):
    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("mounted-tok\n")
    reloader = secret_reload.reloader_from_mount(tmp_path)
    assert reloader.last_known.primary == "mounted-tok"


def test_reloader_from_mount_registers_extra_callbacks(tmp_path: Path):
    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("t1")
    fired: list[secret_reload.AuthTokenSnapshot] = []
    reloader = secret_reload.reloader_from_mount(
        tmp_path, extra_callbacks=[lambda snap: fired.append(snap)]
    )
    assert reloader.callback_count == 1

    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("t2")
    assert reloader.reload() is True
    assert fired and fired[-1].primary == "t2"


def test_read_mounted_field_prefers_file_over_env(tmp_path: Path, monkeypatch):
    name = secret_reload.FILE_ACCOUNT_SID
    (tmp_path / name).write_text("ACfile\n")
    monkeypatch.setenv(name, "ACenv")
    assert secret_reload.read_mounted_field(name, mount=tmp_path) == "ACfile"


def test_read_mounted_field_falls_back_to_env(tmp_path: Path, monkeypatch):
    name = secret_reload.FILE_ACCOUNT_SID
    monkeypatch.setenv(name, "ACenv")
    assert secret_reload.read_mounted_field(name, mount=tmp_path) == "ACenv"


def test_read_mounted_field_returns_none_when_neither_present(tmp_path: Path, monkeypatch):
    name = secret_reload.FILE_ACCOUNT_SID
    monkeypatch.delenv(name, raising=False)
    assert secret_reload.read_mounted_field(name, mount=tmp_path) is None


# ---------------------------------------------------------------------------
# End-to-end wire-up: file rewrite -> SecretReloader -> rebuild callback
# rebuilds a TwilioSignatureValidator with the rotated token. This is
# the actual T061 acceptance path.
# ---------------------------------------------------------------------------


def test_end_to_end_rotation_rebuilds_signature_validator(tmp_path: Path):
    """Simulate the full no-restart rotation:

    1. Pod boots with primary=v1 in the projected mount.
    2. SecretReloader is built and a rebuild callback is registered.
    3. Operator rotates the upstream Secret; the kubelet rewrites the
       file in-place to v2 and adds a previous=v1 slot.
    4. SIGHUP fires; the callback receives the fresh snapshot and
       rebuilds the validator.
    5. Requests signed with v2 validate; requests signed with v1
       (in-flight during the cutover) also validate via the
       previous-token fast path.
    """

    # Load the signature module via the same loader pattern.
    sig_src = Path(__file__).resolve().parent.parent / "src" / "signature.py"
    spec = importlib.util.spec_from_file_location("whatsapp_signature_e2e", sig_src)
    assert spec and spec.loader
    sig = importlib.util.module_from_spec(spec)
    sys.modules["whatsapp_signature_e2e"] = sig
    spec.loader.exec_module(sig)

    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("v1", encoding="utf-8")
    reloader = secret_reload.reloader_from_mount(tmp_path)

    holder: dict[str, object] = {
        "validator": sig.TwilioSignatureValidator(auth_token="v1")
    }

    def rebuild(snap: secret_reload.AuthTokenSnapshot) -> None:
        assert snap.primary is not None
        holder["validator"] = sig.TwilioSignatureValidator(
            auth_token=snap.primary,
            previous_auth_token=snap.previous,
        )

    reloader.register(rebuild)

    # --- Operator rotates the upstream Secret ---
    (tmp_path / secret_reload.FILE_AUTH_TOKEN).write_text("v2", encoding="utf-8")
    (tmp_path / secret_reload.FILE_PREVIOUS_AUTH_TOKEN).write_text(
        "v1", encoding="utf-8"
    )

    assert reloader.reload() is True

    # --- Verify the rebuilt validator accepts both v2 (new) and v1 (in-flight) ---
    url = "https://crm.example.test/whatsapp/webhook"
    params = {"MessageSid": "SM" + "0" * 32, "Body": "hi"}

    sig_v1 = sig.compute_signature(auth_token="v1", url=url, params=params)
    sig_v2 = sig.compute_signature(auth_token="v2", url=url, params=params)

    validator = holder["validator"]
    # No exception => signature accepted.
    validator.verify(url=url, params=params, signature=sig_v2)
    validator.verify(url=url, params=params, signature=sig_v1)


def test_end_to_end_after_cutover_drops_previous_token(tmp_path: Path):
    """End of cutover: operator clears the previous-token slot, the
    kubelet removes the file, the next reload's snapshot has
    previous=None, and the rebuilt validator no longer accepts the
    old token."""

    sig_src = Path(__file__).resolve().parent.parent / "src" / "signature.py"
    spec = importlib.util.spec_from_file_location("whatsapp_signature_e2e2", sig_src)
    assert spec and spec.loader
    sig = importlib.util.module_from_spec(spec)
    sys.modules["whatsapp_signature_e2e2"] = sig
    spec.loader.exec_module(sig)

    primary_path = tmp_path / secret_reload.FILE_AUTH_TOKEN
    previous_path = tmp_path / secret_reload.FILE_PREVIOUS_AUTH_TOKEN
    primary_path.write_text("v2", encoding="utf-8")
    previous_path.write_text("v1", encoding="utf-8")

    reloader = secret_reload.reloader_from_mount(tmp_path)
    holder: dict[str, object] = {
        "validator": sig.TwilioSignatureValidator(
            auth_token="v2", previous_auth_token="v1"
        )
    }

    def rebuild(snap: secret_reload.AuthTokenSnapshot) -> None:
        holder["validator"] = sig.TwilioSignatureValidator(
            auth_token=snap.primary or "",
            previous_auth_token=snap.previous,
        )

    reloader.register(rebuild)

    # --- Operator advances the primary AND drops previous in one rotation ---
    primary_path.write_text("v3", encoding="utf-8")
    previous_path.unlink()

    assert reloader.reload() is True

    url = "https://crm.example.test/whatsapp/webhook"
    params = {"MessageSid": "SM" + "1" * 32, "Body": "later"}
    sig_v1 = sig.compute_signature(auth_token="v1", url=url, params=params)
    sig_v3 = sig.compute_signature(auth_token="v3", url=url, params=params)

    validator = holder["validator"]
    validator.verify(url=url, params=params, signature=sig_v3)  # ok
    with pytest.raises(sig.SignatureVerificationError):
        validator.verify(url=url, params=params, signature=sig_v1)
