"""Integration tests for `services.whatsapp_integration.webhook` (T056).

Acceptance contract
-------------------
T056: "valid signature → 200; tampered signature → 403 + log entry."

We exercise the FastAPI router end-to-end via :class:`TestClient`,
re-using the production :class:`TwilioSignatureValidator` so the
test asserts the real cryptography path — not a fake validator that
returns True.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

_SRC = Path(__file__).resolve().parent.parent / "src"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


signature = _load("whatsapp_signature", _SRC / "signature.py")
webhook = _load("whatsapp_webhook", _SRC / "webhook.py")


TWILIO_AUTH_TOKEN = "12345678901234567890123456789012"
PUBLIC_URL = "https://crm.example.test/whatsapp/webhook"
TWILIO_PARAMS = {
    "MessageSid": "SM" + "a" * 32,
    "AccountSid": "AC" + "b" * 32,
    "From": "whatsapp:+14155238886",
    "To": "whatsapp:+14155551234",
    "Body": "hello from whatsapp",
    "NumMedia": "0",
    "ProfileName": "Alice Tester",
}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def app_and_handler():
    received: list[tuple[dict, str]] = []

    async def handler(message, *, correlation_id):
        received.append((dict(message), correlation_id))

    webhook.reset_for_tests()
    webhook.configure(
        validator=signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN),
        handler=handler,
        public_base_url="https://crm.example.test",
    )

    app = FastAPI()
    app.include_router(webhook.router)
    yield TestClient(app), received

    webhook.reset_for_tests()


# ---------------------------------------------------------------------------
# Acceptance gate 1: valid signature → 200, handler called exactly once.
# ---------------------------------------------------------------------------


def test_valid_signature_returns_200_and_dispatches_to_handler(app_and_handler):
    client, received = app_and_handler

    sig = signature.compute_signature(
        auth_token=TWILIO_AUTH_TOKEN, url=PUBLIC_URL, params=TWILIO_PARAMS
    )

    resp = client.post(
        "/whatsapp/webhook",
        data=TWILIO_PARAMS,
        headers={signature.SIGNATURE_HEADER: sig},
    )
    assert resp.status_code == 200
    assert len(received) == 1

    payload, correlation_id = received[0]
    assert payload["MessageSid"] == TWILIO_PARAMS["MessageSid"]
    assert payload["Body"] == TWILIO_PARAMS["Body"]
    # Default correlation_id falls back to MessageSid when no header set.
    assert correlation_id == TWILIO_PARAMS["MessageSid"]


# ---------------------------------------------------------------------------
# Acceptance gate 2: tampered signature → 403 + canonical security log line.
# ---------------------------------------------------------------------------


def test_tampered_signature_returns_403_and_emits_security_event(
    app_and_handler, caplog
):
    client, received = app_and_handler
    caplog.set_level(logging.WARNING, logger=webhook.logger.name)

    # Sign the original body, then tamper with the body before posting.
    sig = signature.compute_signature(
        auth_token=TWILIO_AUTH_TOKEN, url=PUBLIC_URL, params=TWILIO_PARAMS
    )
    tampered = dict(TWILIO_PARAMS, Body="tampered payload")

    resp = client.post(
        "/whatsapp/webhook",
        data=tampered,
        headers={signature.SIGNATURE_HEADER: sig},
    )
    assert resp.status_code == 403
    assert resp.json() == {"detail": signature.REASON_SIGNATURE_MISMATCH}
    assert received == []

    sec_records = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == webhook.SECURITY_EVENT
    ]
    assert len(sec_records) == 1
    assert sec_records[0].reason == signature.REASON_SIGNATURE_MISMATCH
    assert sec_records[0].message_sid == TWILIO_PARAMS["MessageSid"]


# ---------------------------------------------------------------------------
# Missing header → 403 + reason="missing_signature_header".
# ---------------------------------------------------------------------------


def test_missing_signature_header_returns_403(app_and_handler, caplog):
    client, received = app_and_handler
    caplog.set_level(logging.WARNING, logger=webhook.logger.name)

    resp = client.post("/whatsapp/webhook", data=TWILIO_PARAMS)
    assert resp.status_code == 403
    assert resp.json() == {"detail": signature.REASON_MISSING_HEADER}
    assert received == []

    sec_records = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == webhook.SECURITY_EVENT
    ]
    assert len(sec_records) == 1
    assert sec_records[0].reason == signature.REASON_MISSING_HEADER


# ---------------------------------------------------------------------------
# Wrong-token signature (someone signed with a different account's token).
# ---------------------------------------------------------------------------


def test_wrong_token_signature_returns_403(app_and_handler, caplog):
    client, received = app_and_handler
    caplog.set_level(logging.WARNING, logger=webhook.logger.name)

    sig = signature.compute_signature(
        auth_token="someone-elses-token-xxxxxxxxxxxx",
        url=PUBLIC_URL,
        params=TWILIO_PARAMS,
    )
    resp = client.post(
        "/whatsapp/webhook",
        data=TWILIO_PARAMS,
        headers={signature.SIGNATURE_HEADER: sig},
    )
    assert resp.status_code == 403
    assert received == []

    sec_records = [
        r
        for r in caplog.records
        if getattr(r, "event", None) == webhook.SECURITY_EVENT
    ]
    assert len(sec_records) == 1
    assert sec_records[0].reason == signature.REASON_SIGNATURE_MISMATCH


# ---------------------------------------------------------------------------
# X-Correlation-Id header is honoured when present (overrides MessageSid).
# ---------------------------------------------------------------------------


def test_correlation_id_header_is_honoured(app_and_handler):
    client, received = app_and_handler

    sig = signature.compute_signature(
        auth_token=TWILIO_AUTH_TOKEN, url=PUBLIC_URL, params=TWILIO_PARAMS
    )
    resp = client.post(
        "/whatsapp/webhook",
        data=TWILIO_PARAMS,
        headers={
            signature.SIGNATURE_HEADER: sig,
            webhook.CORRELATION_HEADER: "trace-from-ingress-abc123",
        },
    )
    assert resp.status_code == 200
    assert received[0][1] == "trace-from-ingress-abc123"


# ---------------------------------------------------------------------------
# Forwarded-header URL reconstruction works when no public base URL is set.
# ---------------------------------------------------------------------------


def test_url_reconstruction_from_forwarded_headers():
    """Without a configured public base URL, the receiver must reconstruct
    the URL from `X-Forwarded-Proto` + `X-Forwarded-Host`. This is the
    path that runs in local dev behind no ingress override."""

    received: list = []

    async def handler(message, *, correlation_id):
        received.append(message)

    webhook.reset_for_tests()
    webhook.configure(
        validator=signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN),
        handler=handler,
    )

    app = FastAPI()
    app.include_router(webhook.router)
    client = TestClient(app)

    # Sign against the URL the receiver will reconstruct from headers.
    forwarded_url = "https://crm.example.test/whatsapp/webhook"
    sig = signature.compute_signature(
        auth_token=TWILIO_AUTH_TOKEN, url=forwarded_url, params=TWILIO_PARAMS
    )

    resp = client.post(
        "/whatsapp/webhook",
        data=TWILIO_PARAMS,
        headers={
            signature.SIGNATURE_HEADER: sig,
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "crm.example.test",
        },
    )
    assert resp.status_code == 200
    assert len(received) == 1

    webhook.reset_for_tests()
