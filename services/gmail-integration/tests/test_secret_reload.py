"""Unit tests for ``services.gmail_integration.secret_reload`` (T051)."""

from __future__ import annotations

import importlib.util
import logging
import signal
import sys
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Module loader (matches the pattern used by other gmail-integration tests).
# ---------------------------------------------------------------------------

_SRC_DIR = Path(__file__).resolve().parent.parent / "src"


def _load(name: str):
    src = _SRC_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(
        f"services.gmail_integration.{name}", src
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"services.gmail_integration.{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


oauth = _load("oauth")
secret_reload = _load("secret_reload")


# ---------------------------------------------------------------------------
# FileBackedRefreshTokenStore
# ---------------------------------------------------------------------------


def test_file_backed_store_returns_none_when_missing(tmp_path: Path):
    store = secret_reload.FileBackedRefreshTokenStore(tmp_path / "nope")
    assert store.load() is None


def test_file_backed_store_strips_whitespace(tmp_path: Path):
    p = tmp_path / "tok"
    p.write_text("  abc-123  \n", encoding="utf-8")
    store = secret_reload.FileBackedRefreshTokenStore(p)
    assert store.load() == "abc-123"


def test_file_backed_store_treats_empty_as_none(tmp_path: Path):
    p = tmp_path / "tok"
    p.write_text("   \n", encoding="utf-8")
    store = secret_reload.FileBackedRefreshTokenStore(p)
    assert store.load() is None


def test_file_backed_store_picks_up_in_place_rewrite(tmp_path: Path):
    """The kubelet rewrites the projected file on Secret update; the
    store MUST observe the new value on the next load() — that is the
    whole point of T051's no-restart contract."""

    p = tmp_path / "tok"
    p.write_text("v1", encoding="utf-8")
    store = secret_reload.FileBackedRefreshTokenStore(p)
    assert store.load() == "v1"

    p.write_text("v2", encoding="utf-8")
    assert store.load() == "v2"


# ---------------------------------------------------------------------------
# SecretReloader: change detection + callback fan-out
# ---------------------------------------------------------------------------


class _MutableStore:
    """Minimal in-memory ``RefreshTokenStore`` for unit tests."""

    def __init__(self, value: str | None) -> None:
        self.value = value

    def load(self) -> str | None:
        return self.value

    def save(self, refresh_token: str) -> None:  # pragma: no cover
        self.value = refresh_token


def test_reload_no_change_returns_false_and_skips_callbacks(caplog):
    store = _MutableStore("same")
    reloader = secret_reload.SecretReloader(store=store)
    fired = []
    reloader.register(lambda: fired.append(1))

    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)
    assert reloader.reload() is False
    assert fired == []
    assert not [
        r for r in caplog.records if getattr(r, "event", None) == "gmail.oauth.token_rotated"
    ]


def test_reload_on_change_fires_callbacks_and_logs_canonical_event(caplog):
    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)
    fired = []
    reloader.register(lambda: fired.append("a"))
    reloader.register(lambda: fired.append("b"))

    store.value = "v2"
    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)
    assert reloader.reload() is True
    assert fired == ["a", "b"]

    rotated = [
        r for r in caplog.records if getattr(r, "event", None) == "gmail.oauth.token_rotated"
    ]
    assert len(rotated) == 1
    assert rotated[0].had_previous is True
    assert rotated[0].has_current is True
    assert rotated[0].callbacks == 2


def test_reload_callback_failure_does_not_break_other_callbacks(caplog):
    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)

    def boom() -> None:
        raise RuntimeError("kaboom")

    fired = []
    reloader.register(boom)
    reloader.register(lambda: fired.append("ok"))

    store.value = "v2"
    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)
    assert reloader.reload() is True
    assert fired == ["ok"]
    failed = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "gmail.oauth.reload_callback_failed"
    ]
    assert len(failed) == 1


def test_reload_advances_last_known_token():
    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)
    assert reloader.last_known_token == "v1"

    store.value = "v2"
    reloader.reload()
    assert reloader.last_known_token == "v2"

    # Second reload with no change is a no-op.
    assert reloader.reload() is False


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


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="SIGHUP only on POSIX")
def test_sighup_triggers_reload(caplog, monkeypatch):
    """Send a real SIGHUP to the test process and confirm the handler
    rotates the in-process token."""

    import os

    store = _MutableStore("v1")
    reloader = secret_reload.SecretReloader(store=store)
    fired = []
    reloader.register(lambda: fired.append("reloaded"))

    assert reloader.install_signal_handler() is True

    store.value = "v2"
    caplog.set_level(logging.INFO, logger=secret_reload.logger.name)

    os.kill(os.getpid(), signal.SIGHUP)
    # Give the signal handler a chance to run; signal.signal handlers
    # run synchronously on the next bytecode boundary, so a no-op
    # statement is enough.
    _ = 0

    rotated = [
        r for r in caplog.records if getattr(r, "event", None) == "gmail.oauth.token_rotated"
    ]
    assert rotated, "SIGHUP should have driven a reload"
    assert fired == ["reloaded"]


# ---------------------------------------------------------------------------
# reloader_from_mount + read_mounted_field
# ---------------------------------------------------------------------------


def test_reloader_from_mount_reads_token_file(tmp_path: Path):
    (tmp_path / secret_reload.FILE_REFRESH_TOKEN).write_text("mounted-tok\n")
    reloader = secret_reload.reloader_from_mount(tmp_path)
    assert reloader.last_known_token == "mounted-tok"


def test_reloader_from_mount_registers_extra_callbacks(tmp_path: Path):
    (tmp_path / secret_reload.FILE_REFRESH_TOKEN).write_text("t1")
    fired = []
    reloader = secret_reload.reloader_from_mount(
        tmp_path, extra_callbacks=[lambda: fired.append("x")]
    )
    assert reloader.callback_count == 1

    (tmp_path / secret_reload.FILE_REFRESH_TOKEN).write_text("t2")
    assert reloader.reload() is True
    assert fired == ["x"]


def test_read_mounted_field_prefers_file_over_env(tmp_path: Path, monkeypatch):
    name = "GMAIL_OAUTH_CLIENT_ID"
    (tmp_path / name).write_text("from-file\n")
    monkeypatch.setenv(name, "from-env")
    assert secret_reload.read_mounted_field(name, mount=tmp_path) == "from-file"


def test_read_mounted_field_falls_back_to_env(tmp_path: Path, monkeypatch):
    name = "GMAIL_OAUTH_CLIENT_ID"
    monkeypatch.setenv(name, "from-env")
    assert secret_reload.read_mounted_field(name, mount=tmp_path) == "from-env"


def test_read_mounted_field_returns_none_when_neither_present(tmp_path: Path, monkeypatch):
    name = "GMAIL_OAUTH_CLIENT_ID"
    monkeypatch.delenv(name, raising=False)
    assert secret_reload.read_mounted_field(name, mount=tmp_path) is None


# ---------------------------------------------------------------------------
# Wire-up against the real EnvRefreshTokenStore is intentionally not
# tested here — that store reads os.environ at every call, which the
# T051 design explicitly does not rely on for live rotation. The
# FileBackedRefreshTokenStore + SecretReloader pair is the contract.
# ---------------------------------------------------------------------------


def test_file_backed_store_satisfies_oauth_protocol():
    """Sanity: the file-backed store should be substitutable for the env
    store in ``GmailOAuth`` without TypeErrors."""

    store = secret_reload.FileBackedRefreshTokenStore("/dev/null")
    client = oauth.OAuthClientConfig(client_id="cid", client_secret="csec")
    obj = oauth.GmailOAuth(client=client, store=store)
    # has_token is the only method we can exercise without google libs.
    assert obj.has_token() in (False, True)
