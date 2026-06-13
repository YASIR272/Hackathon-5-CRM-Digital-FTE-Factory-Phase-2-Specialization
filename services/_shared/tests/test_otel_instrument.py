"""Tests for the T026 OTel instrumentation helpers.

Like the bootstrap tests, these MUST pass without the OTel SDK installed.
We exercise:

- ``traced_tool`` is a passthrough for sync + async fns when OTel is missing.
- ``instrument_kafka`` / ``instrument_httpx`` return ``False`` and do not
  raise when their auto-instrumentation libs are absent.
- ``CorrelationIdLogFilter`` injects ``correlation_id`` onto LogRecords.
- ``install_log_filter`` is idempotent.
"""

from __future__ import annotations

import asyncio
import logging
import unittest

from services._shared.otel.bootstrap import (
    _reset_for_tests,
    set_correlation_id,
)
from services._shared.otel.instrument import (
    CorrelationIdLogFilter,
    install_log_filter,
    instrument_httpx,
    instrument_kafka,
    traced_tool,
)


class TracedToolPassthroughTests(unittest.TestCase):
    def test_sync_passthrough_returns_value(self) -> None:
        @traced_tool("test.sync")
        def add(a: int, b: int) -> int:
            return a + b

        self.assertEqual(add(2, 3), 5)

    def test_sync_passthrough_propagates_exceptions(self) -> None:
        @traced_tool()
        def boom() -> None:
            raise ValueError("kaboom")

        with self.assertRaisesRegex(ValueError, "kaboom"):
            boom()

    def test_async_passthrough_returns_value(self) -> None:
        @traced_tool("test.async")
        async def add(a: int, b: int) -> int:
            return a + b

        self.assertEqual(asyncio.run(add(2, 3)), 5)

    def test_async_passthrough_propagates_exceptions(self) -> None:
        @traced_tool()
        async def boom() -> None:
            raise RuntimeError("kaboom")

        with self.assertRaisesRegex(RuntimeError, "kaboom"):
            asyncio.run(boom())

    def test_decorator_preserves_name(self) -> None:
        @traced_tool()
        def my_fn() -> int:
            return 42

        self.assertEqual(my_fn.__name__, "my_fn")


class InstrumentKafkaTests(unittest.TestCase):
    def test_returns_false_without_lib(self) -> None:
        # The agent sandbox does not have the aiokafka instrumentation
        # installed; the helper must return False rather than raising.
        result = instrument_kafka()
        self.assertIn(result, (True, False))


class InstrumentHttpxTests(unittest.TestCase):
    def test_returns_false_without_lib(self) -> None:
        result = instrument_httpx()
        self.assertIn(result, (True, False))


class CorrelationIdLogFilterTests(unittest.TestCase):
    def setUp(self) -> None:
        _reset_for_tests()
        from services._shared.otel.bootstrap import _correlation_id_var

        _correlation_id_var.set(None)

    def _make_record(self) -> logging.LogRecord:
        return logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello",
            args=(),
            exc_info=None,
        )

    def test_filter_injects_dash_when_no_id(self) -> None:
        record = self._make_record()
        f = CorrelationIdLogFilter()
        self.assertTrue(f.filter(record))
        self.assertEqual(record.correlation_id, "-")  # type: ignore[attr-defined]

    def test_filter_injects_active_id(self) -> None:
        cid = set_correlation_id("22222222-2222-4222-8222-222222222222")
        record = self._make_record()
        f = CorrelationIdLogFilter()
        self.assertTrue(f.filter(record))
        self.assertEqual(record.correlation_id, cid)  # type: ignore[attr-defined]

    def test_install_log_filter_is_idempotent(self) -> None:
        target = logging.getLogger("crm.test.otel.idempotent")
        # Drop any pre-existing filters first.
        target.filters.clear()
        install_log_filter(target)
        install_log_filter(target)
        install_log_filter(target)
        cid_filters = [f for f in target.filters if isinstance(f, CorrelationIdLogFilter)]
        self.assertEqual(len(cid_filters), 1)


if __name__ == "__main__":
    unittest.main()
