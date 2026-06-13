"""Unit tests for `services.gmail_integration.oauth` (T045)."""

from __future__ import annotations

import os
from unittest import mock

import pytest

# Module-under-test path is `services/gmail-integration/src/oauth.py`. Tests
# import via the source-relative path so they run without needing the project
# installed.
import importlib.util
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src" / "oauth.py"
spec = importlib.util.spec_from_file_location("gmail_oauth", _SRC)
assert spec and spec.loader
oauth = importlib.util.module_from_spec(spec)
sys.modules["gmail_oauth"] = oauth
spec.loader.exec_module(oauth)


# ---------------------------------------------------------------------------
# OAuthClientConfig.from_env
# ---------------------------------------------------------------------------


def test_client_config_loads_from_env(monkeypatch):
    monkeypatch.setenv(oauth.ENV_CLIENT_ID, "abc.apps.googleusercontent.com")
    monkeypatch.setenv(oauth.ENV_CLIENT_SECRET, "shh")
    cfg = oauth.OAuthClientConfig.from_env()
    assert cfg.client_id == "abc.apps.googleusercontent.com"
    assert cfg.client_secret == "shh"


def test_client_config_rejects_missing_env(monkeypatch):
    monkeypatch.delenv(oauth.ENV_CLIENT_ID, raising=False)
    monkeypatch.delenv(oauth.ENV_CLIENT_SECRET, raising=False)
    with pytest.raises(RuntimeError, match="must be set"):
        oauth.OAuthClientConfig.from_env()


# ---------------------------------------------------------------------------
# In-memory store round-trip
# ---------------------------------------------------------------------------


def test_in_memory_store_round_trip():
    store = oauth.InMemoryRefreshTokenStore()
    assert store.load() is None
    store.save("rt-1")
    assert store.load() == "rt-1"
    store.save("rt-2")
    assert store.load() == "rt-2"


def test_env_store_reads_and_save_is_noop(monkeypatch, caplog):
    monkeypatch.setenv(oauth.ENV_REFRESH_TOKEN, "rt-from-env")
    s = oauth.EnvRefreshTokenStore()
    assert s.load() == "rt-from-env"
    # save() must not write to env (process-global side effect we never want)
    s.save("ignored")
    assert os.environ[oauth.ENV_REFRESH_TOKEN] == "rt-from-env"


# ---------------------------------------------------------------------------
# GmailOAuth.has_token / get_credentials
# ---------------------------------------------------------------------------


def test_has_token_reflects_store():
    cfg = oauth.OAuthClientConfig(client_id="cid", client_secret="cs")
    empty = oauth.GmailOAuth(cfg, oauth.InMemoryRefreshTokenStore())
    assert empty.has_token() is False
    full = oauth.GmailOAuth(cfg, oauth.InMemoryRefreshTokenStore("rt"))
    assert full.has_token() is True


def test_get_credentials_raises_without_token():
    cfg = oauth.OAuthClientConfig(client_id="cid", client_secret="cs")
    g = oauth.GmailOAuth(cfg, oauth.InMemoryRefreshTokenStore())
    with pytest.raises(RuntimeError, match="run `python -m services.gmail_integration.oauth authorize`"):
        g.get_credentials()


def test_scope_floor_rejects_extra_scopes():
    cfg = oauth.OAuthClientConfig(client_id="cid", client_secret="cs")
    g = oauth.GmailOAuth(cfg, oauth.InMemoryRefreshTokenStore("rt"))

    fake_creds = mock.Mock()
    fake_creds.scopes = list(oauth.GMAIL_SCOPES) + [
        "https://www.googleapis.com/auth/gmail.modify"
    ]
    with pytest.raises(RuntimeError, match="unexpected scopes"):
        g._enforce_scope_floor(fake_creds)


def test_scope_floor_accepts_exact_scopes():
    cfg = oauth.OAuthClientConfig(client_id="cid", client_secret="cs")
    g = oauth.GmailOAuth(cfg, oauth.InMemoryRefreshTokenStore("rt"))
    fake_creds = mock.Mock()
    fake_creds.scopes = list(oauth.GMAIL_SCOPES)
    g._enforce_scope_floor(fake_creds)  # no raise


def test_get_credentials_uses_stored_token(monkeypatch):
    cfg = oauth.OAuthClientConfig(client_id="cid", client_secret="cs")
    store = oauth.InMemoryRefreshTokenStore("rt-stored")
    g = oauth.GmailOAuth(cfg, store)

    captured = {}

    class _FakeCreds:
        scopes = list(oauth.GMAIL_SCOPES)

        def __init__(self, **kwargs):
            captured.update(kwargs)

        def refresh(self, request):
            captured["refreshed_with"] = request

    fake_credentials_module = mock.Mock(Credentials=_FakeCreds)
    fake_request_module = mock.Mock(Request=lambda: "request-sentinel")

    with mock.patch.dict(
        "sys.modules",
        {
            "google": mock.Mock(),
            "google.oauth2": mock.Mock(),
            "google.oauth2.credentials": fake_credentials_module,
            "google.auth": mock.Mock(),
            "google.auth.transport": mock.Mock(),
            "google.auth.transport.requests": fake_request_module,
        },
    ):
        creds = g.get_credentials()

    assert isinstance(creds, _FakeCreds)
    assert captured["refresh_token"] == "rt-stored"
    assert captured["client_id"] == "cid"
    assert captured["scopes"] == list(oauth.GMAIL_SCOPES)
    assert captured["refreshed_with"] == "request-sentinel"


# ---------------------------------------------------------------------------
# authorize() — idempotent secret-store write
# ---------------------------------------------------------------------------


def test_authorize_persists_refresh_token():
    cfg = oauth.OAuthClientConfig(client_id="cid", client_secret="cs")
    store = oauth.InMemoryRefreshTokenStore()

    class _FakeFlow:
        credentials = mock.Mock(refresh_token="rt-new")

        @classmethod
        def from_client_config(cls, *args, **kwargs):
            return cls()

        def authorization_url(self, **kwargs):
            return ("https://accounts.google.com/o/oauth2/auth?...", "state")

        def fetch_token(self, code: str) -> None:
            assert code == "auth-code-from-operator"

        redirect_uri = ""

    class _Provider:
        def obtain(self, auth_url: str) -> str:
            assert auth_url.startswith("https://accounts.google.com/")
            return "auth-code-from-operator"

    fake_module = mock.Mock(Flow=_FakeFlow)
    with mock.patch.dict(
        "sys.modules",
        {
            "google_auth_oauthlib": mock.Mock(),
            "google_auth_oauthlib.flow": fake_module,
        },
    ):
        token = oauth.authorize(client=cfg, store=store, code_provider=_Provider())

    assert token == "rt-new"
    assert store.load() == "rt-new"


def test_authorize_rejects_when_google_returns_no_refresh_token():
    cfg = oauth.OAuthClientConfig(client_id="cid", client_secret="cs")
    store = oauth.InMemoryRefreshTokenStore()

    class _FakeFlow:
        credentials = mock.Mock(refresh_token=None)

        @classmethod
        def from_client_config(cls, *args, **kwargs):
            return cls()

        def authorization_url(self, **kwargs):
            return ("https://accounts.google.com/o/oauth2/auth", "state")

        def fetch_token(self, code: str) -> None:
            return None

        redirect_uri = ""

    class _Provider:
        def obtain(self, auth_url: str) -> str:
            return "code"

    fake_module = mock.Mock(Flow=_FakeFlow)
    with mock.patch.dict(
        "sys.modules",
        {
            "google_auth_oauthlib": mock.Mock(),
            "google_auth_oauthlib.flow": fake_module,
        },
    ):
        with pytest.raises(RuntimeError, match="did not return a refresh token"):
            oauth.authorize(client=cfg, store=store, code_provider=_Provider())
