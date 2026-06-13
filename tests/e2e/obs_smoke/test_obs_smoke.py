"""Pytest harness for the T030 observability smoke test.

This file runs the exact same convergence loop as `smoke.py` but is gated
by the env var `OBS_SMOKE_LIVE=1`. CI MUST NOT set that flag — the test
skips by default so unit-test runs (T027 ci.yml `unit-tests` job) stay
green even though the staging endpoints are unreachable from the runner.

Operators flip the gate when running against a live cluster:

    OBS_SMOKE_LIVE=1 \\
    API_URL=http://localhost:8080 \\
    TEMPO_URL=http://localhost:3200 \\
    LOKI_URL=http://localhost:3100 \\
    PROM_URL=http://localhost:9090 \\
    pytest tests/e2e/obs_smoke/test_obs_smoke.py -v
"""

from __future__ import annotations

import os

import pytest

from tests.e2e.obs_smoke import smoke as smoke_module


pytestmark = pytest.mark.skipif(
    os.environ.get("OBS_SMOKE_LIVE") != "1",
    reason="set OBS_SMOKE_LIVE=1 to run the live observability smoke test",
)


def test_correlation_id_lands_in_all_three_signals() -> None:
    """A single synthetic request must produce a correlated trace + log + metric."""
    rc = smoke_module.main([])
    assert rc == 0, (
        "T030 acceptance failed: at least one of {Tempo trace, Loki log, "
        "Prometheus metric} did not converge within the timeout. "
        "See stdout for per-signal drill-in URLs."
    )
