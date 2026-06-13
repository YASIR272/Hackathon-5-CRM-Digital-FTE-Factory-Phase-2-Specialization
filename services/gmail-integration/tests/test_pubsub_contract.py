"""Contract test for `gmail-webhook.openapi.yaml` (T050).

Asserts that the Pydantic models in
``services/gmail-integration/src/pubsub_handler.py`` and the JSON
shape of the OpenAPI contract are mutually consistent:

* Every example in the OpenAPI doc that *should* validate, validates
  against the JSON Schema extracted from `components.schemas`.
* Every example in the OpenAPI doc that *should* fail validation,
  fails. Specifically the ``missing_required_field`` example must be
  rejected by both the JSON Schema *and* the Pydantic model — otherwise
  the contract has drifted from the runtime.

This is the binary acceptance gate for T050: "valid + invalid payloads
correctly accepted/rejected by the schema; contract test passes."
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator, ValidationError

# ---------------------------------------------------------------------------
# Load the OpenAPI doc
# ---------------------------------------------------------------------------

_REPO = Path(__file__).resolve().parents[3]
_OPENAPI = _REPO / "specs" / "001-phase3-integration" / "contracts" / "gmail-webhook.openapi.yaml"


@pytest.fixture(scope="module")
def openapi_doc() -> dict:
    with _OPENAPI.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@pytest.fixture(scope="module")
def envelope_validator(openapi_doc: dict) -> Draft202012Validator:
    """Build a JSON Schema validator for `PubSubEnvelope` with refs
    resolved against the OpenAPI components map."""

    components = openapi_doc["components"]["schemas"]

    # OpenAPI 3.1 schemas are JSON Schema 2020-12 — direct compile.
    # The `$ref: '#/components/schemas/X'` references are resolved by
    # passing the whole document as the registry root.
    schema = {
        "$ref": "#/components/schemas/PubSubEnvelope",
        "components": {"schemas": components},
        "$defs": components,
    }
    # Rewrite refs to use $defs so jsonschema can resolve locally
    # without a full network store.
    rewritten = _rewrite_refs(schema)
    return Draft202012Validator(rewritten)


def _rewrite_refs(node):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str) and v.startswith("#/components/schemas/"):
                out[k] = v.replace("#/components/schemas/", "#/$defs/")
            else:
                out[k] = _rewrite_refs(v)
        return out
    if isinstance(node, list):
        return [_rewrite_refs(item) for item in node]
    return node


# ---------------------------------------------------------------------------
# Load the runtime Pydantic models
# ---------------------------------------------------------------------------


def _load_handler_module():
    src = _REPO / "services" / "gmail-integration" / "src" / "pubsub_handler.py"
    spec = importlib.util.spec_from_file_location("pubsub_handler_for_contract", src)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["pubsub_handler_for_contract"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def handler_module():
    return _load_handler_module()


# ---------------------------------------------------------------------------
# Pull examples out of the OpenAPI doc
# ---------------------------------------------------------------------------


def _request_examples(doc: dict) -> dict:
    return doc["paths"]["/pubsub/push"]["post"]["requestBody"]["content"][
        "application/json"
    ]["examples"]


# ---------------------------------------------------------------------------
# Tests — JSON Schema side
# ---------------------------------------------------------------------------


def test_valid_envelope_passes_schema(openapi_doc, envelope_validator):
    payload = _request_examples(openapi_doc)["valid_envelope"]["value"]
    errors = list(envelope_validator.iter_errors(payload))
    assert errors == []


def test_malformed_data_payload_still_passes_envelope_schema(
    openapi_doc, envelope_validator
):
    """The `malformed_data` example is a *schema-valid* envelope whose
    `data` happens to base64-decode to non-JSON. The envelope schema
    must accept it (the runtime is what will discard it with 200
    `status=discarded`)."""

    payload = _request_examples(openapi_doc)["malformed_data"]["value"]
    errors = list(envelope_validator.iter_errors(payload))
    assert errors == []


def test_missing_required_field_fails_schema(openapi_doc, envelope_validator):
    """`subscription` is required at the envelope root — a missing
    value must be rejected by the JSON Schema."""

    payload = _request_examples(openapi_doc)["missing_required_field"]["value"]
    with pytest.raises(ValidationError):
        envelope_validator.validate(payload)


def test_unknown_top_level_property_is_rejected(envelope_validator):
    """`additionalProperties: false` on the envelope guards against
    field drift — adding a new top-level field on the wire without
    updating the contract would silently slip through otherwise."""

    payload = {
        "message": {"data": "eyJ4Ijoxfg=="},
        "subscription": "projects/p/subscriptions/s",
        "rogue_field": "should not be allowed",
    }
    with pytest.raises(ValidationError):
        envelope_validator.validate(payload)


# ---------------------------------------------------------------------------
# Tests — Pydantic side (the runtime that actually serves traffic)
# ---------------------------------------------------------------------------


def test_pydantic_envelope_accepts_valid_example(openapi_doc, handler_module):
    payload = _request_examples(openapi_doc)["valid_envelope"]["value"]
    env = handler_module.PubSubEnvelope.model_validate(payload)
    assert env.subscription.startswith("projects/")
    assert env.message.data  # base64 string preserved verbatim


def test_pydantic_envelope_rejects_missing_subscription(
    openapi_doc, handler_module
):
    """Pydantic and JSON Schema MUST agree on what's invalid — if they
    disagree, the contract has drifted from the runtime."""

    from pydantic import ValidationError as PydanticValidationError

    payload = _request_examples(openapi_doc)["missing_required_field"]["value"]
    with pytest.raises(PydanticValidationError):
        handler_module.PubSubEnvelope.model_validate(payload)


def test_gmail_notification_decodes_from_valid_data(
    openapi_doc, handler_module
):
    """End-to-end fidelity check: the base64-encoded `data` from the
    valid example decodes to a JSON `GmailNotification` that round-
    trips through the runtime Pydantic model."""

    import base64
    import json

    payload = _request_examples(openapi_doc)["valid_envelope"]["value"]
    raw = base64.b64decode(payload["message"]["data"])
    obj = json.loads(raw)
    notification = handler_module.GmailNotification.model_validate(obj)
    assert notification.email_address == "support@crm.test"
    assert notification.history_id == 12345


# ---------------------------------------------------------------------------
# Document-level invariants
# ---------------------------------------------------------------------------


def test_openapi_version_is_3_1(openapi_doc):
    """OpenAPI 3.1 aligns with JSON Schema 2020-12 — required so the
    schemas are interpretable as plain JSON Schema."""

    assert openapi_doc["openapi"] == "3.1.0"


def test_endpoint_is_pubsub_push(openapi_doc):
    """The user pinned the path explicitly: `POST /pubsub/push`.
    Guard against future docs accidentally drifting back to the
    placeholder `/gmail/push` that appeared in tasks.md."""

    assert "/pubsub/push" in openapi_doc["paths"]
    assert "post" in openapi_doc["paths"]["/pubsub/push"]


def test_documents_403_security_violation_response(openapi_doc):
    responses = openapi_doc["paths"]["/pubsub/push"]["post"]["responses"]
    assert "403" in responses
    desc = responses["403"]["description"]
    assert "security" in desc.lower() or "oidc" in desc.lower()
