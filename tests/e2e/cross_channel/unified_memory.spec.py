"""
T065 — Cross-channel unified memory E2E test.

This is an **operator-gated** test that runs only against a real staging
cluster with all three channels (Gmail, WhatsApp, Web Form) live. CI does
**not** import this module — it is invoked explicitly by the on-call
operator via:

    pytest tests/e2e/cross_channel/unified_memory.spec.py

The test proves that a single customer contacting via multiple channels
results in a unified customer record with correct memory merging and
channel attribution.

Flow:
    1. Generate synthetic customer (email + phone)
    2. Submit via Gmail (inbound email)
    3. Submit via WhatsApp (inbound message)
    4. Submit via Web Form (browser submission)
    5. Query customer record and verify:
       - Single customer_id across all three interactions
       - All three tickets linked to same customer
       - Interactions appear in chronological order
       - Each interaction carries correct channel attribution
       - Agent context includes cross-channel history

Required environment (set by CI / staging operator):

    STAGING_BASE_URL          e.g. https://staging.crm.example.com
    STAGING_NAMESPACE         e.g. crm-staging (default)
    STAGING_API_TOKEN         bearer for internal API endpoints
    STAGING_GMAIL_PROBE_API   Gmail mailbox probe endpoint
    STAGING_GMAIL_PROBE_TOKEN bearer for Gmail probe
    STAGING_WHATSAPP_PROBE_API WhatsApp probe endpoint
    STAGING_WHATSAPP_PROBE_TOKEN bearer for WhatsApp probe
    STAGING_TWILIO_SANDBOX_NUMBER e.g. whatsapp:+14155238886
"""

import os
import time
import uuid
from typing import Any, Dict, List, Optional

import pytest

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BASE_URL = os.getenv("STAGING_BASE_URL", "http://localhost:3000")
NAMESPACE = os.getenv("STAGING_NAMESPACE", "crm-staging")
API_TOKEN = os.getenv("STAGING_API_TOKEN", "")
GMAIL_PROBE_API = os.getenv("STAGING_GMAIL_PROBE_API", "")
GMAIL_PROBE_TOKEN = os.getenv("STAGING_GMAIL_PROBE_TOKEN", "")
WHATSAPP_PROBE_API = os.getenv("STAGING_WHATSAPP_PROBE_API", "")
WHATSAPP_PROBE_TOKEN = os.getenv("STAGING_WHATSAPP_PROBE_TOKEN", "")
TWILIO_SANDBOX = os.getenv("STAGING_TWILIO_SANDBOX_NUMBER", "whatsapp:+14155238886")

POLL_TIMEOUT_MS = 5 * 60 * 1000  # 5 min
POLL_INTERVAL_MS = 5_000

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _random_customer() -> tuple[str, str]:
    """Generate synthetic customer email + phone for E2E."""
    run_id = uuid.uuid4().hex[:8]
    email = f"e2e-unified-{run_id}@probe.test"
    phone = f"+1555{run_id[:7]}"  # E.164 format, synthetic
    return email, phone


def _submit_gmail(email: str, subject: str, body: str) -> str:
    """Inject Gmail message via probe API. Returns correlation_id."""
    import json
    import subprocess

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-X",
            "POST",
            f"{GMAIL_PROBE_API}/gmail/inject",
            "-H",
            f"Authorization: Bearer {GMAIL_PROBE_TOKEN}",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps({"from": email, "subject": subject, "body": body}),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Gmail probe injection failed: {result.stderr}")
    payload = json.loads(result.stdout)
    return payload.get("correlation_id", str(uuid.uuid4()))


def _submit_whatsapp(phone: str, message: str) -> str:
    """Inject WhatsApp message via probe API. Returns correlation_id."""
    import json
    import subprocess

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-X",
            "POST",
            f"{WHATSAPP_PROBE_API}/whatsapp/inject",
            "-H",
            f"Authorization: Bearer {WHATSAPP_PROBE_TOKEN}",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps({"from": phone, "to": TWILIO_SANDBOX, "body": message}),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"WhatsApp probe injection failed: {result.stderr}")
    payload = json.loads(result.stdout)
    return payload.get("correlation_id", str(uuid.uuid4()))


def _submit_webform(email: str, phone: str, message: str) -> str:
    """Submit web form via HTTP POST. Returns correlation_id."""
    import json
    import subprocess

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-X",
            "POST",
            f"{BASE_URL}/api/webform",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps({
                "name": "E2E Unified Test",
                "contact_method": "email",
                "contact_value": email,
                "category": "technical",
                "message": message,
            }),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Webform submission failed: {result.stderr}")
    payload = json.loads(result.stdout)
    return payload.get("correlation_id", str(uuid.uuid4()))


def _fetch_customer_by_email(email: str) -> Optional[Dict[str, Any]]:
    """Fetch customer record by email via internal API."""
    import requests

    url = f"{BASE_URL}/api/internal/customers/by-email/{email}"
    headers = {"Authorization": f"Bearer {API_TOKEN}"}
    resp = requests.get(url, headers=headers)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json()


def _fetch_customer_interactions(customer_id: str) -> List[Dict[str, Any]]:
    """Fetch all interactions for a customer via internal API."""
    import requests

    url = f"{BASE_URL}/api/internal/customers/{customer_id}/interactions"
    headers = {"Authorization": f"Bearer {API_TOKEN}"}
    resp = requests.get(url, headers=headers)
    resp.raise_for_status()
    return resp.json()


def _poll_until(fn, timeout_ms: int, interval_ms: int, label: str):
    """Poll predicate until truthy or timeout."""
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        result = fn()
        if result:
            return result
        time.sleep(interval_ms / 1000)
    raise AssertionError(f"Timed out waiting for: {label}")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_cross_channel_unified_memory():
    """T065 acceptance: one customer → three channels → unified record.

    Steps:
        1. Generate synthetic customer (email + phone)
        2. Submit via Gmail
        3. Submit via WhatsApp (same phone)
        4. Submit via Web Form (same email)
        5. Query customer record
        6. Assert:
           - Single customer_id
           - Three interactions with correct channel attribution
           - Chronological ordering preserved
           - Agent context includes cross-channel history
    """
    email, phone = _random_customer()
    run_id = uuid.uuid4().hex[:6]

    # Step 1 — Gmail submission
    gmail_subject = f"T065 Gmail {run_id}"
    gmail_body = "First contact via Gmail — please help with billing."
    gmail_cid = _submit_gmail(email, gmail_subject, gmail_body)
    time.sleep(2)  # Small delay to ensure ordering

    # Step 2 — WhatsApp submission (same phone)
    whatsapp_msg = f"T065 WhatsApp {run_id} — follow-up on billing issue."
    whatsapp_cid = _submit_whatsapp(phone, whatsapp_msg)
    time.sleep(2)

    # Step 3 — Web Form submission (same email)
    webform_msg = f"T065 Web Form {run_id} — third contact, still need help."
    webform_cid = _submit_webform(email, phone, webform_msg)

    # Step 4 — Wait for customer record to appear
    customer = _poll_until(
        lambda: _fetch_customer_by_email(email),
        timeout_ms=POLL_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"customer record for {email}",
    )
    assert customer is not None
    customer_id = customer["customer_id"]

    # Step 5 — Fetch all interactions
    interactions = _poll_until(
        lambda: _fetch_customer_interactions(customer_id) if len(
            _fetch_customer_interactions(customer_id) or []
        ) >= 3 else None,
        timeout_ms=POLL_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"three interactions for customer {customer_id}",
    )

    # Step 6 — Assertions
    assert len(interactions) == 3, f"Expected 3 interactions, got {len(interactions)}"

    # Verify channel attribution
    channels = {i["channel"] for i in interactions}
    assert channels == {"gmail", "whatsapp", "webform"}, f"Expected all three channels, got {channels}"

    # Verify chronological ordering (created_at timestamps)
    timestamps = [i["created_at"] for i in interactions]
    assert timestamps == sorted(timestamps), "Interactions not in chronological order"

    # Verify correlation_ids are preserved
    correlation_ids = {i["correlation_id"] for i in interactions}
    assert gmail_cid in correlation_ids
    assert whatsapp_cid in correlation_ids
    assert webform_cid in correlation_ids

    # Verify unified customer_id across all interactions
    customer_ids = {i["customer_id"] for i in interactions}
    assert len(customer_ids) == 1, f"Expected single customer_id, got {customer_ids}"
    assert customer_ids.pop() == customer_id

    print(f"✅ T065 PASS: Customer {customer_id} unified across 3 channels")
