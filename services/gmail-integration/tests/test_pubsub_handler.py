"""Unit tests for `services.gmail_integration.pubsub_handler` (T046)."""

from __future__ import annotations

import base64
import importlib.util
import json
import logging
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

_SRC = Path(__file__).resolve().parent.parent / "src" / "pubsub_handler.py"
spec = importlib.util.spec_from_file_location("pubsub_handler", _SRC)
assert spec and spec.loader
pubsub_handler = importlib.util.module_from_spec(spec)
sys.modules["pubsub_handler"] = pubsub_handler
spec.loader.exec_module(pubsub_handler)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


class _FakeVerifier:
    """In-memory verifier — accepts a single known good token."""

    def __init__(self, good_token: str = "good-token") -> None:
        self.good_token = good_token

    def verify(self, token: str):
        if token != self.good_token:
            raise ValueError("token mismatch")
        return {
            "iss": "https://accounts.google.com",
            "aud": "https://example.test/pubsub/push",
            "email": "pubsub-pusher@project.iam.gserviceaccount.com",
            "email_verified": True,
        }


def _envelope(history_id: int = 12345, mailbox: str = "support@example.com") -> dict:
    payload = {"emailAddress": mailbox, "historyId": history_id}
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    return {
        "message": {
            "data": encoded,
            "messageId": "msg-1",
            "publishTime": "2026-04-28T00:00:00Z",
        },
        "subscription": "projects/p/subscriptions/sub",
    }


@pytest.fixture
def app_and_handler():
    received = []

    async def handler(notification):
        received.append(notification)

    pubsub_handler.configure(verifier=_FakeVerifier(), handler=handler)
    app = FastAPI()
    app.include_router(pubsub_handler.router)
    yield TestClient(app), received


# ---------------------------------------------------------------------------
# Acceptance: valid token returns 200 + handler called once
# ---------------------------------------------------------------------------


def test_valid_token_accepts_and_dispatches(app_and_handler):
    client, received = app_and_handler
    resp = client.post(
        "/pubsub/push",
        json=_envelope(),
        headers={"Authorization": "Bearer good-token"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"status": "accepted"}
    assert len(received) == 1
    assert received[0].email_address == "support@example.com"
    assert received[0].history_id == 12345


# ---------------------------------------------------------------------------
# Acceptance: tampered token returns 403 + emits security-event log line
# ---------------------------------------------------------------------------


def test_tampered_token_returns_403_and_emits_security_event(app_and_handler, caplog):
    client, received = app_and_handler
    caplog.set_level(logging.WARNING, logger=pubsub_handler.logger.name)

    resp = client.post(
        "/pubsub/push",
        json=_envelope(),
        headers={"Authorization": "Bearer tampered-token"},
    )
    assert resp.status_code == 403
    assert resp.json() == {"detail": "oidc_verification_failed"}
    assert received == []

    # The single canonical security-event log line MUST fire exactly
    # once with event="gmail.pubsub.security_violation".
    sec_records = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "gmail.pubsub.security_violation"
    ]
    assert len(sec_records) == 1
    assert sec_records[0].reason == "oidc_verification_failed"
    assert "token mismatch" in sec_records[0].error


def test_missing_authorization_returns_403_and_emits_security_event(app_and_handler, caplog):
    client, _ = app_and_handler
    caplog.set_level(logging.WARNING, logger=pubsub_handler.logger.name)

    resp = client.post("/pubsub/push", json=_envelope())
    assert resp.status_code == 403
    assert resp.json() == {"detail": "missing_bearer_token"}

    sec_records = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == "gmail.pubsub.security_violation"
    ]
    assert len(sec_records) == 1
    assert sec_records[0].reason == "missing_bearer_token"


def test_non_bearer_authorization_returns_403(app_and_handler):
    client, _ = app_and_handler
    resp = client.post(
        "/pubsub/push",
        json=_envelope(),
        headers={"Authorization": "Basic Zm9vOmJhcg=="},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Edge: malformed payload acks (200) instead of looping forever
# ---------------------------------------------------------------------------


def test_malformed_data_is_acked_not_retried(app_and_handler):
    client, received = app_and_handler
    bad = _envelope()
    bad["message"]["data"] = base64.b64encode(b"not-json{").decode()
    resp = client.post(
        "/pubsub/push",
        json=bad,
        headers={"Authorization": "Bearer good-token"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"status": "discarded"}
    assert received == []


def test_extract_bearer_strips_and_validates():
    assert pubsub_handler._extract_bearer(None) is None
    assert pubsub_handler._extract_bearer("") is None
    assert pubsub_handler._extract_bearer("Bearer ") is None
    assert pubsub_handler._extract_bearer("Bearer abc") == "abc"
    assert pubsub_handler._extract_bearer("Bearer  abc  ") == "abc"
    assert pubsub_handler._extract_bearer("Token abc") is None
