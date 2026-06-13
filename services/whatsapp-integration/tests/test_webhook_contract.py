"""Contract test for `whatsapp-webhook.openapi.yaml` (T060).

Two-surface contract check, mirroring Gmail's T050 pattern:

* **JSON Schema side** — every example in the OpenAPI doc that *should*
  validate, validates against the schema extracted from
  `components.schemas.TwilioWhatsAppInbound`. The `missing_required_field`
  example fails validation (proves `required: [MessageSid, …]` is
  enforced). An unknown vendor field is allowed (proves
  `additionalProperties: true` — Twilio adds new fields freely).

* **Runtime side** — the *valid* example, when posted to the receiver
  with a matching `X-Twilio-Signature`, returns 200 and reaches the
  configured handler. The runtime is the source of truth for
  signature semantics; the schema is the source of truth for the
  field set the dedup handler depends on. If either drifts from
  the other, exactly one of the two assertions fails and the test
  names which side.

Acceptance gate (T060)
----------------------
"Schema lints and validates representative payloads."
⇒ Provable in unit scope via jsonschema validation + a TestClient
round-trip with the production `TwilioSignatureValidator`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, ValidationError


_REPO = Path(__file__).resolve().parents[3]
_OPENAPI = (
    _REPO
    / "specs"
    / "001-phase3-integration"
    / "contracts"
    / "whatsapp-webhook.openapi.yaml"
)
_WA_SRC = _REPO / "services" / "whatsapp-integration" / "src"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


signature = _load("whatsapp_signature", _WA_SRC / "signature.py")
webhook = _load("whatsapp_webhook", _WA_SRC / "webhook.py")


# ---------------------------------------------------------------------------
# Load the OpenAPI doc + build a JSON Schema validator
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def openapi_doc() -> dict:
    with _OPENAPI.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@pytest.fixture(scope="module")
def inbound_validator(openapi_doc: dict) -> Draft202012Validator:
    components = openapi_doc["components"]["schemas"]
    schema = {
        "$ref": "#/$defs/TwilioWhatsAppInbound",
        "$defs": components,
    }
    return Draft202012Validator(_rewrite_refs(schema))


def _rewrite_refs(node):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str) and v.startswith(
                "#/components/schemas/"
            ):
                out[k] = v.replace("#/components/schemas/", "#/$defs/")
            else:
                out[k] = _rewrite_refs(v)
        return out
    if isinstance(node, list):
        return [_rewrite_refs(item) for item in node]
    return node


def _examples(openapi_doc: dict) -> dict:
    return (
        openapi_doc["paths"]["/whatsapp/webhook"]["post"]["requestBody"]
        ["content"]["application/x-www-form-urlencoded"]["examples"]
    )


# ---------------------------------------------------------------------------
# Document-level invariants
# ---------------------------------------------------------------------------


def test_openapi_version_is_3_1(openapi_doc):
    """OpenAPI 3.1 aligns with JSON Schema 2020-12; locking this down
    prevents an accidental downgrade that would break the contract
    test's schema-extraction step."""
    assert openapi_doc["openapi"].startswith("3.1")


def test_endpoint_is_whatsapp_webhook(openapi_doc):
    """The receiver is wired at `POST /whatsapp/webhook` — guard
    against a docs drift back to a placeholder path."""
    assert "/whatsapp/webhook" in openapi_doc["paths"]
    assert "post" in openapi_doc["paths"]["/whatsapp/webhook"]


def test_documents_403_security_violation_response(openapi_doc):
    op = openapi_doc["paths"]["/whatsapp/webhook"]["post"]
    assert "403" in op["responses"]


def test_security_event_reasons_documented(openapi_doc):
    """The 403 description MUST enumerate the vocabulary the receiver
    emits — Loki alerts depend on this list staying in sync."""
    desc = openapi_doc["paths"]["/whatsapp/webhook"]["post"]["responses"]["403"][
        "description"
    ]
    for reason in (
        signature.REASON_MISSING_HEADER,
        signature.REASON_SIGNATURE_MISMATCH,
        signature.REASON_EMPTY_AUTH_TOKEN,
    ):
        assert reason in desc, f"403 description missing reason {reason!r}"


# ---------------------------------------------------------------------------
# JSON Schema validation: each documented example
# ---------------------------------------------------------------------------


def test_valid_text_message_example_validates(openapi_doc, inbound_validator):
    example = _examples(openapi_doc)["valid_text_message"]["value"]
    inbound_validator.validate(example)


def test_media_message_example_validates(openapi_doc, inbound_validator):
    example = _examples(openapi_doc)["media_message"]["value"]
    inbound_validator.validate(example)


def test_missing_required_field_example_is_rejected(openapi_doc, inbound_validator):
    example = _examples(openapi_doc)["missing_required_field"]["value"]
    with pytest.raises(ValidationError):
        inbound_validator.validate(example)


def test_unknown_vendor_field_is_allowed(openapi_doc, inbound_validator):
    """Twilio adds new fields freely — the schema must allow them
    (`additionalProperties: true`) so a vendor expansion does not
    require a schema bump."""
    example = dict(_examples(openapi_doc)["valid_text_message"]["value"])
    example["NewTwilioFieldFromTheFuture"] = "whatever"
    inbound_validator.validate(example)


# ---------------------------------------------------------------------------
# Pattern enforcement on the load-bearing fields
# ---------------------------------------------------------------------------


def test_messagesid_pattern_rejects_non_sm_prefix(openapi_doc, inbound_validator):
    bad = dict(_examples(openapi_doc)["valid_text_message"]["value"])
    bad["MessageSid"] = "MM" + "a" * 32  # MM is the Media SID prefix
    with pytest.raises(ValidationError):
        inbound_validator.validate(bad)


def test_from_pattern_rejects_non_whatsapp_prefix(openapi_doc, inbound_validator):
    bad = dict(_examples(openapi_doc)["valid_text_message"]["value"])
    bad["From"] = "sms:+14155551234"
    with pytest.raises(ValidationError):
        inbound_validator.validate(bad)


# ---------------------------------------------------------------------------
# Runtime side — receiver actually accepts the documented example.
# ---------------------------------------------------------------------------


TWILIO_AUTH_TOKEN = "12345678901234567890123456789012"
PUBLIC_URL = "https://crm.example.invalid/whatsapp/webhook"


def test_valid_example_round_trips_through_receiver(openapi_doc):
    """End-to-end fidelity: the documented `valid_text_message` example
    is signed with the production validator's algorithm and the
    receiver dispatches it to the configured handler. Drift between
    the schema and the runtime fails exactly here."""

    example = _examples(openapi_doc)["valid_text_message"]["value"]

    received: list = []

    async def handler(message, *, correlation_id):
        received.append(dict(message))

    webhook.reset_for_tests()
    webhook.configure(
        validator=signature.TwilioSignatureValidator(TWILIO_AUTH_TOKEN),
        handler=handler,
        public_base_url="https://crm.example.invalid",
    )

    app = FastAPI()
    app.include_router(webhook.router)
    client = TestClient(app)

    sig = signature.compute_signature(
        auth_token=TWILIO_AUTH_TOKEN, url=PUBLIC_URL, params=example
    )
    resp = client.post(
        "/whatsapp/webhook",
        data=example,
        headers={signature.SIGNATURE_HEADER: sig},
    )

    assert resp.status_code == 200
    assert len(received) == 1
    assert received[0]["MessageSid"] == example["MessageSid"]
    assert received[0]["Body"] == example["Body"]

    webhook.reset_for_tests()
