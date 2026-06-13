"""Unit tests for the public web-form endpoint (T034).

These run WITHOUT Redis or Kafka. The router exposes dependency-injection
hooks (`_override_rate_limiter` / `_override_kafka_publisher`) and reads the
reCAPTCHA secret from the env (absent → verifier skipped in dev), so we mount
the router into a bare FastAPI app and drive it with `TestClient` + in-process
fakes. The live Kafka publish + Redis-backed limit + reCAPTCHA score check
are exercised by the staging-gated e2e suite (`tests/e2e/test_webform_e2e.py`);
here we lock the request-handling contract:

* CSRF double-submit (header must equal cookie)        → 403 on mismatch
* per-IP rate limit (20/hour)                          → 429 + Retry-After
* per-customer rate limit (100/hour)                   → 429 + Retry-After
* Pydantic body validation                             → 422
* happy path                                           → 202 + envelope + Kafka publish
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import routers.webform as webform

CSRF = "test-csrf-token"
_GOOD_HEADERS = {webform.CSRF_HEADER: CSRF}
_GOOD_BODY = {
    "name": "Ada Lovelace",
    "contact_method": "email",
    "contact_value": "ada@example.com",
    "category": "billing",
    "message": "I need help with my invoice please.",
}


# --------------------------------------------------------------------------- fakes
class CountingRateLimiter:
    """Records every hit; returns the post-increment count (like Redis INCR)."""

    def __init__(self):
        self.counts: dict[str, int] = {}

    async def hit(self, key: str, limit: int, window_seconds: int) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]


class RecordingPublisher:
    def __init__(self):
        self.published: list[dict] = []

    async def publish(self, topic, value, key=None, headers=None):
        self.published.append(
            {"topic": topic, "value": value, "key": key, "headers": headers}
        )


@pytest.fixture
def client(monkeypatch):
    """Bare app with only the web-form router + fresh fakes per test."""
    # No reCAPTCHA secret in unit scope → verifier is skipped (dev behaviour).
    monkeypatch.delenv("RECAPTCHA_SECRET_KEY", raising=False)

    limiter = CountingRateLimiter()
    publisher = RecordingPublisher()
    webform._override_rate_limiter(limiter)
    webform._override_kafka_publisher(publisher)

    app = FastAPI()
    app.include_router(webform.router)
    c = TestClient(app)
    # Set the CSRF cookie once on the client instance (avoids the per-request
    # cookies= deprecation); individual tests override the header to test CSRF.
    c.cookies.set(webform.CSRF_COOKIE, CSRF)
    c.limiter = limiter  # type: ignore[attr-defined]
    c.publisher = publisher  # type: ignore[attr-defined]
    try:
        yield c
    finally:
        # Reset module singletons so tests don't leak into each other / the
        # rest of the suite.
        webform._RATE_LIMITER_SINGLETON = None
        webform._KAFKA_SINGLETON = None


# --------------------------------------------------------------------------- happy path
def test_happy_path_returns_202_and_publishes(client):
    resp = client.post(
        "/api/webform", json=_GOOD_BODY, headers=_GOOD_HEADERS
    )
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["status"] == "accepted"
    assert body["message_id"] and body["correlation_id"]
    # correlation_id echoed back as a response header for the browser.
    assert resp.headers.get(webform.CORRELATION_HEADER) == body["correlation_id"]
    # Exactly one Kafka message to the inbound.webform topic, keyed by message_id.
    assert len(client.publisher.published) == 1
    msg = client.publisher.published[0]
    assert msg["topic"] == webform.INBOUND_WEBFORM_TOPIC
    assert msg["key"] == body["message_id"].encode("utf-8")


def test_correlation_id_is_propagated_when_supplied(client):
    cid = "123e4567-e89b-42d3-a456-426614174000"
    headers = {**_GOOD_HEADERS, webform.CORRELATION_HEADER: cid}
    resp = client.post(
        "/api/webform", json=_GOOD_BODY, headers=headers
    )
    assert resp.status_code == 202
    assert resp.json()["correlation_id"] == cid


# --------------------------------------------------------------------------- CSRF
def test_csrf_mismatch_is_403(client):
    # Client carries the good cookie; the header disagrees → mismatch.
    resp = client.post(
        "/api/webform",
        json=_GOOD_BODY,
        headers={webform.CSRF_HEADER: "wrong"},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "csrf_token_invalid"


def test_csrf_missing_cookie_is_403(client):
    client.cookies.clear()  # no crm_csrf cookie at all → reject
    resp = client.post("/api/webform", json=_GOOD_BODY, headers=_GOOD_HEADERS)
    assert resp.status_code == 403


# --------------------------------------------------------------------------- rate limits
def test_per_ip_rate_limit_returns_429_with_retry_after(client):
    # 20/hour per IP; the 21st request from the same IP trips the gate.
    ok = 0
    for _ in range(webform.RATE_LIMIT_PER_IP):
        r = client.post(
            "/api/webform", json=_GOOD_BODY, headers=_GOOD_HEADERS
        )
        if r.status_code == 202:
            ok += 1
    assert ok == webform.RATE_LIMIT_PER_IP
    blocked = client.post(
        "/api/webform", json=_GOOD_BODY, headers=_GOOD_HEADERS
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "rate_limit_ip_exceeded"
    assert blocked.headers.get("Retry-After") == str(webform.RATE_LIMIT_WINDOW_SECONDS)


def test_per_customer_rate_limit_returns_429(client):
    # Vary the source IP each call so the per-IP gate never fires first; the
    # per-customer gate (100/hour, keyed on contact_value) is what we exercise.
    for i in range(webform.RATE_LIMIT_PER_CUSTOMER):
        r = client.post(
            "/api/webform",
            json=_GOOD_BODY,
            headers={**_GOOD_HEADERS, "x-forwarded-for": f"10.0.0.{i % 250}"},
        )
        assert r.status_code == 202, (i, r.text)
    blocked = client.post(
        "/api/webform",
        json=_GOOD_BODY,
        headers={**_GOOD_HEADERS, "x-forwarded-for": "10.0.1.1"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "rate_limit_customer_exceeded"


# --------------------------------------------------------------------------- validation
def test_short_message_is_422(client):
    bad = {**_GOOD_BODY, "message": "too short"}  # < 10 chars
    resp = client.post(
        "/api/webform", json=bad, headers=_GOOD_HEADERS
    )
    assert resp.status_code == 422


def test_bad_email_contact_value_is_422(client):
    bad = {**_GOOD_BODY, "contact_value": "not-an-email"}
    resp = client.post(
        "/api/webform", json=bad, headers=_GOOD_HEADERS
    )
    assert resp.status_code == 422


def test_phone_contact_method_accepts_phone(client):
    body = {
        **_GOOD_BODY,
        "contact_method": "phone",
        "contact_value": "+1 555 0100",
    }
    resp = client.post(
        "/api/webform", json=body, headers=_GOOD_HEADERS
    )
    assert resp.status_code == 202
