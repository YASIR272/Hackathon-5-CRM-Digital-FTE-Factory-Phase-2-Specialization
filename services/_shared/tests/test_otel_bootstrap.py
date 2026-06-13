"""Tests for the T026 OTel bootstrap module.

These tests MUST pass even when the OpenTelemetry SDK is not installed —
that is the design contract of the bootstrap module. We exercise:

- ``OTelSettings`` env-driven config (env_prefix=OTEL_).
- ``current_correlation_id`` / ``set_correlation_id`` round-trip.
- ``configure_tracing`` idempotency latch + SDK-disabled flag.
- ``configure_tracing`` graceful degradation when SDK is missing.

The instrumentation helpers (``instrument_fastapi``, ``instrument_kafka``,
``instrument_httpx``, ``traced_tool``) are exercised indirectly via the
import-safety checks in ``test_otel_instrument.py``.
"""

from __future__ import annotations

import os
import unittest

from services._shared.otel.bootstrap import (
    CORRELATION_ID_BAGGAGE_KEY,
    CORRELATION_ID_HEADER,
    OTelSettings,
    _reset_for_tests,
    configure_tracing,
    current_correlation_id,
    set_correlation_id,
)


class CorrelationIdRoundTripTests(unittest.TestCase):
    def setUp(self) -> None:
        _reset_for_tests()
        # Clear any leftover context-var so every test starts clean.
        set_correlation_id(None)
        # Re-clear via direct contextvars access to drop the value entirely.
        from services._shared.otel.bootstrap import _correlation_id_var

        _correlation_id_var.set(None)

    def test_set_returns_provided_value(self) -> None:
        cid = "11111111-1111-4111-8111-111111111111"
        returned = set_correlation_id(cid)
        self.assertEqual(returned, cid)
        self.assertEqual(current_correlation_id(), cid)

    def test_set_generates_uuid_when_missing(self) -> None:
        returned = set_correlation_id(None)
        self.assertEqual(len(returned), 36)
        self.assertEqual(returned.count("-"), 4)
        self.assertEqual(current_correlation_id(), returned)

    def test_set_generates_uuid_when_empty_string(self) -> None:
        returned = set_correlation_id("")
        self.assertEqual(len(returned), 36)

    def test_initial_correlation_id_is_none(self) -> None:
        from services._shared.otel.bootstrap import _correlation_id_var

        _correlation_id_var.set(None)
        self.assertIsNone(current_correlation_id())


class OTelSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        # Snapshot env so changes do not leak across tests.
        self._snapshot = os.environ.copy()
        for key in list(os.environ.keys()):
            if key.startswith("OTEL_"):
                del os.environ[key]

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._snapshot)

    def test_defaults(self) -> None:
        s = OTelSettings()
        self.assertEqual(
            s.exporter_otlp_endpoint,
            "http://tempo.monitoring.svc.cluster.local:4317",
        )
        self.assertEqual(s.exporter_otlp_protocol, "grpc")
        self.assertTrue(s.exporter_otlp_insecure)
        self.assertEqual(s.deployment_environment, "staging")
        self.assertFalse(s.sdk_disabled)

    def test_env_overrides(self) -> None:
        os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = "http://custom:4317"
        os.environ["OTEL_DEPLOYMENT_ENVIRONMENT"] = "test"
        os.environ["OTEL_SDK_DISABLED"] = "true"
        s = OTelSettings()
        self.assertEqual(s.exporter_otlp_endpoint, "http://custom:4317")
        self.assertEqual(s.deployment_environment, "test")
        self.assertTrue(s.sdk_disabled)


class ConfigureTracingTests(unittest.TestCase):
    def setUp(self) -> None:
        _reset_for_tests()

    def test_disabled_via_settings_returns_false(self) -> None:
        s = OTelSettings(sdk_disabled=True)
        self.assertFalse(configure_tracing("api", settings=s))

    def test_idempotent_second_call_returns_false(self) -> None:
        s = OTelSettings(sdk_disabled=True)
        first = configure_tracing("api", settings=s)
        second = configure_tracing("api", settings=s)
        self.assertFalse(first)  # disabled path -> False
        self.assertFalse(second)  # already configured -> False

    def test_first_call_after_reset_can_return_true(self) -> None:
        # We can't assert True without the SDK installed; we assert that
        # the latch trips after the first call regardless of which branch
        # ran (the post-condition that matters for production).
        configure_tracing("api")
        from services._shared.otel.bootstrap import _configured

        self.assertTrue(_configured)


class ConstantsTests(unittest.TestCase):
    def test_baggage_key(self) -> None:
        self.assertEqual(CORRELATION_ID_BAGGAGE_KEY, "correlation_id")

    def test_header_is_lowercase(self) -> None:
        # Header must be lowercase — Starlette/FastAPI lowercase headers
        # before lookup, and case mismatches silently miss.
        self.assertEqual(CORRELATION_ID_HEADER, CORRELATION_ID_HEADER.lower())


if __name__ == "__main__":
    unittest.main()
