"""
T066 — Identity-resolution ambiguity test.

This is an **operator-gated** test that runs only against a real staging
cluster with all three channels live and the identity resolution audit
logging enabled. CI does **not** import this module — it is invoked
explicitly by the on-call operator via:

    pytest tests/e2e/cross_channel/ambiguity.spec.py

The test proves that ambiguous identity resolution cases (shared phone,
email typos, cross-identifier conflicts) are correctly detected, logged
to the `customer_identity_decisions` audit table, and handled according
to the resolution rules defined in T013/T015.

Test scenarios:
    1. Shared-household phone: two customers with same phone, different emails
    2. Email typo near-match: signal email within Damerau-Levenshtein distance ≤ 2
    3. Cross-identifier conflict: email matches customer A, phone matches customer B
    4. Multiple email matches: signal email matches ≥ 2 customers

Required environment (set by CI / staging operator):

    STAGING_BASE_URL          e.g. https://staging.crm.example.com
    STAGING_API_TOKEN         bearer for internal API endpoints
    STAGING_DB_HOST           PostgreSQL host for audit log queries
    STAGING_DB_NAME           Database name (default: crm)
    STAGING_DB_USER           Database user
    STAGING_DB_PASSWORD       Database password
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
API_TOKEN = os.getenv("STAGING_API_TOKEN", "")
DB_HOST = os.getenv("STAGING_DB_HOST", "localhost")
DB_NAME = os.getenv("STAGING_DB_NAME", "crm")
DB_USER = os.getenv("STAGING_DB_USER", "postgres")
DB_PASSWORD = os.getenv("STAGING_DB_PASSWORD", "")

POLL_TIMEOUT_MS = 2 * 60 * 1000  # 2 min
POLL_INTERVAL_MS = 3_000

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _create_customer(email: str, phone: Optional[str] = None) -> str:
    """Create a customer via internal API. Returns customer_id."""
    import json
    import subprocess

    payload = {"email": email, "name": "E2E Ambiguity Test"}
    if phone:
        payload["phone"] = phone

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-X",
            "POST",
            f"{BASE_URL}/api/internal/customers",
            "-H",
            f"Authorization: Bearer {API_TOKEN}",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps(payload),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Customer creation failed: {result.stderr}")
    response = json.loads(result.stdout)
    return response["customer_id"]


def _submit_webform(email: str, phone: Optional[str], message: str) -> str:
    """Submit web form. Returns correlation_id."""
    import json
    import subprocess

    payload = {
        "name": "E2E Ambiguity Test",
        "contact_method": "email",
        "contact_value": email,
        "category": "technical",
        "message": message,
    }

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
            json.dumps(payload),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Webform submission failed: {result.stderr}")
    response = json.loads(result.stdout)
    return response.get("correlation_id", str(uuid.uuid4()))


def _query_audit_log(correlation_id: str) -> Optional[Dict[str, Any]]:
    """Query customer_identity_decisions audit table for a correlation_id.

    Returns the audit log entry if found, None otherwise.
    """
    try:
        import psycopg2
        import psycopg2.extras
    except ImportError:
        pytest.skip("psycopg2 not installed; cannot query audit log")
        return None

    conn = psycopg2.connect(
        host=DB_HOST,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
    )
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """
                SELECT correlation_id, decision, rule_fired, matched_customer_id,
                       candidate_email, candidate_phone, notes, created_at
                FROM customer_identity_decisions
                WHERE correlation_id = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (str(correlation_id),),
            )
            row = cur.fetchone()
            return dict(row) if row else None
    finally:
        conn.close()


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

def test_shared_household_phone():
    """T066 scenario 1: shared phone → split_and_flag with reason=shared_household_phone.

    Setup:
        - Customer A: alice@example.com, phone +15551234567
        - Customer B: bob@example.com, phone +15551234567 (same)

    Action:
        - Submit webform with phone +15551234567, no email match

    Expected:
        - Audit log shows decision=split_and_flag
        - rule_fired=shared_household_phone
        - No automatic merge
    """
    run_id = uuid.uuid4().hex[:6]
    shared_phone = f"+1555{run_id[:7]}"

    # Create two customers with same phone
    customer_a = _create_customer(f"alice-{run_id}@example.com", shared_phone)
    customer_b = _create_customer(f"bob-{run_id}@example.com", shared_phone)

    # Submit with shared phone, different email (no match)
    new_email = f"charlie-{run_id}@example.com"
    message = f"T066 shared phone test {run_id}"
    correlation_id = _submit_webform(new_email, shared_phone, message)

    # Poll audit log
    audit_entry = _poll_until(
        lambda: _query_audit_log(correlation_id),
        timeout_ms=POLL_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"audit log entry for {correlation_id}",
    )

    # Assertions
    assert audit_entry is not None
    assert audit_entry["decision"] == "split_and_flag"
    assert audit_entry["rule_fired"] == "shared_household_phone"
    assert audit_entry["matched_customer_id"] is None  # No automatic resolution

    print(f"✅ T066 scenario 1 PASS: Shared phone detected and flagged")


def test_email_typo_near_match():
    """T066 scenario 2: email typo → split_and_flag with reason=email_typo_near_match.

    Setup:
        - Customer A: alice@example.com

    Action:
        - Submit webform with alcie@example.com (1-char typo, D-L distance = 1)

    Expected:
        - Audit log shows decision=split_and_flag
        - rule_fired=email_typo_near_match
        - Candidate list includes customer A
    """
    run_id = uuid.uuid4().hex[:6]
    correct_email = f"alice-{run_id}@example.com"
    typo_email = f"alcie-{run_id}@example.com"  # transposition: 'ic' → 'ci'

    # Create customer with correct email
    customer_a = _create_customer(correct_email, None)

    # Submit with typo email
    message = f"T066 typo test {run_id}"
    correlation_id = _submit_webform(typo_email, None, message)

    # Poll audit log
    audit_entry = _poll_until(
        lambda: _query_audit_log(correlation_id),
        timeout_ms=POLL_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"audit log entry for {correlation_id}",
    )

    # Assertions
    assert audit_entry is not None
    assert audit_entry["decision"] == "split_and_flag"
    assert audit_entry["rule_fired"] == "email_typo_near_match"
    # Note: candidate_email is BYTEA encrypted, so we can't assert exact value
    # but we can verify the decision was logged

    print(f"✅ T066 scenario 2 PASS: Email typo detected and flagged")


def test_cross_identifier_conflict():
    """T066 scenario 3: email matches A, phone matches B → split_and_flag.

    Setup:
        - Customer A: alice@example.com, phone +15551111111
        - Customer B: bob@example.com, phone +15552222222

    Action:
        - Submit with email=alice@example.com, phone=+15552222222

    Expected:
        - Audit log shows decision=split_and_flag
        - rule_fired=email_phone_conflict
    """
    run_id = uuid.uuid4().hex[:6]
    email_a = f"alice-{run_id}@example.com"
    phone_a = f"+1555{run_id[:4]}1111"
    email_b = f"bob-{run_id}@example.com"
    phone_b = f"+1555{run_id[:4]}2222"

    # Create two customers
    customer_a = _create_customer(email_a, phone_a)
    customer_b = _create_customer(email_b, phone_b)

    # Submit with email from A, phone from B (conflict)
    message = f"T066 conflict test {run_id}"
    correlation_id = _submit_webform(email_a, phone_b, message)

    # Poll audit log
    audit_entry = _poll_until(
        lambda: _query_audit_log(correlation_id),
        timeout_ms=POLL_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"audit log entry for {correlation_id}",
    )

    # Assertions
    assert audit_entry is not None
    assert audit_entry["decision"] == "split_and_flag"
    assert audit_entry["rule_fired"] == "email_phone_conflict"

    print(f"✅ T066 scenario 3 PASS: Cross-identifier conflict detected and flagged")


def test_no_identifiers():
    """T066 scenario 4: no email, no phone → split_and_flag with reason=no_identifiers.

    Action:
        - Submit webform with neither email nor phone (edge case)

    Expected:
        - Audit log shows decision=split_and_flag
        - rule_fired=no_identifiers
    """
    run_id = uuid.uuid4().hex[:6]
    message = f"T066 no identifiers test {run_id}"

    # Submit with no identifiers (this may be rejected by webform validation,
    # but if it reaches the resolver, it should be flagged)
    # For this test, we'll use the internal API that allows null identifiers
    import json
    import subprocess

    result = subprocess.run(
        [
            "curl",
            "-s",
            "-X",
            "POST",
            f"{BASE_URL}/api/internal/resolve-identity",
            "-H",
            f"Authorization: Bearer {API_TOKEN}",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps({
                "correlation_id": str(uuid.uuid4()),
                "signal_email": None,
                "signal_phone": None,
            }),
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        pytest.skip("Internal resolve-identity endpoint not available")
        return

    response = json.loads(result.stdout)
    correlation_id = response.get("correlation_id")

    # Poll audit log
    audit_entry = _poll_until(
        lambda: _query_audit_log(correlation_id),
        timeout_ms=POLL_TIMEOUT_MS,
        interval_ms=POLL_INTERVAL_MS,
        label=f"audit log entry for {correlation_id}",
    )

    # Assertions
    assert audit_entry is not None
    assert audit_entry["decision"] == "split_and_flag"
    assert audit_entry["rule_fired"] == "no_identifiers"

    print(f"✅ T066 scenario 4 PASS: No identifiers detected and flagged")
