"""T030 — end-to-end observability smoke test (CLI runner).

Generates a fresh `correlation_id`, fires one synthetic request at the api
`/healthz` endpoint with that header, then polls the three observability
backends until each has caught up:

    Tempo  → trace whose root span carries `correlation_id=<id>`
    Loki   → log line whose `correlation_id` label matches `<id>`
    Prom   → at least one HTTP request metric scrape recorded after `t0`

The test PASSES only if all three signals land within 30 seconds of the
synthetic request being accepted (HTTP 200 from /healthz).

Designed to run from a workstation that has port-forwards (or in-cluster
DNS) to:

    api          (port 8080) — the FastAPI service from T026
    Tempo        (port 3200) — query API, e.g. `tempo-query.monitoring`
    Loki         (port 3100) — query API, e.g. `loki-gateway.monitoring`
    Prometheus   (port 9090) — query API, e.g. `prometheus-kube-prometheus-prometheus.monitoring:9090`

Endpoints + tunables come from CLI flags or environment variables (see the
companion README at `tests/e2e/obs_smoke/README.md`).

Exit codes:

    0  — all three signals correlated within the timeout
    1  — one or more signals missing after the timeout (failure detail
         printed per-signal so the operator can drill into the right
         backend without re-running)
    2  — synthetic request itself failed (api unreachable, non-2xx, etc.)
    3  — argparse / config error
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Callable


# ─────────────────────────────────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────────────────────────────────


@dataclass
class SmokeConfig:
    """Runtime knobs for the smoke test."""

    api_url: str
    tempo_url: str
    loki_url: str
    prom_url: str
    timeout_s: float
    poll_interval_s: float
    correlation_id: str
    api_path: str = "/healthz"
    service_name: str = "api"
    metric_name: str = "http_server_requests_total"


def parse_args(argv: list[str]) -> SmokeConfig:
    p = argparse.ArgumentParser(
        prog="t030-obs-smoke",
        description="T030 end-to-end observability smoke test.",
    )
    p.add_argument(
        "--api-url",
        default=os.environ.get("API_URL", "http://localhost:8080"),
        help="Base URL of the api service (default: http://localhost:8080).",
    )
    p.add_argument(
        "--tempo-url",
        default=os.environ.get("TEMPO_URL", "http://localhost:3200"),
        help="Base URL of Tempo's query API (default: http://localhost:3200).",
    )
    p.add_argument(
        "--loki-url",
        default=os.environ.get("LOKI_URL", "http://localhost:3100"),
        help="Base URL of Loki's query API (default: http://localhost:3100).",
    )
    p.add_argument(
        "--prom-url",
        default=os.environ.get("PROM_URL", "http://localhost:9090"),
        help="Base URL of Prometheus' query API (default: http://localhost:9090).",
    )
    p.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("OBS_SMOKE_TIMEOUT", "30")),
        help="Total time to wait for all three signals to converge (default: 30s).",
    )
    p.add_argument(
        "--poll-interval",
        type=float,
        default=float(os.environ.get("OBS_SMOKE_POLL", "2")),
        help="Backoff between polls per signal (default: 2s).",
    )
    p.add_argument(
        "--correlation-id",
        default=os.environ.get("OBS_SMOKE_CID"),
        help="Optional pre-baked correlation_id (default: a fresh UUID4).",
    )
    p.add_argument(
        "--api-path",
        default=os.environ.get("API_PATH", "/healthz"),
        help="Endpoint to hit (default: /healthz).",
    )
    p.add_argument(
        "--service-name",
        default=os.environ.get("OBS_SMOKE_SERVICE", "api"),
        help="OTel service.name to expect on the trace (default: api).",
    )
    p.add_argument(
        "--metric-name",
        default=os.environ.get("OBS_SMOKE_METRIC", "http_server_requests_total"),
        help=(
            "Metric to look for in Prometheus. Either the FastAPI auto-instrumentation "
            "counter or any metric that increments on each /healthz hit."
        ),
    )

    args = p.parse_args(argv)

    if args.timeout <= 0:
        p.error("--timeout must be positive")
    if args.poll_interval <= 0:
        p.error("--poll-interval must be positive")

    return SmokeConfig(
        api_url=args.api_url.rstrip("/"),
        tempo_url=args.tempo_url.rstrip("/"),
        loki_url=args.loki_url.rstrip("/"),
        prom_url=args.prom_url.rstrip("/"),
        timeout_s=args.timeout,
        poll_interval_s=args.poll_interval,
        correlation_id=args.correlation_id or str(uuid.uuid4()),
        api_path=args.api_path or "/healthz",
        service_name=args.service_name,
        metric_name=args.metric_name,
    )


# ─────────────────────────────────────────────────────────────────────────
# HTTP helpers (stdlib only — no external deps so the script can run from
# a CI runner, an operator workstation, or a debug pod with curl-class
# tooling and Python 3.11+ already in scope.)
# ─────────────────────────────────────────────────────────────────────────


def _http_get_json(url: str, timeout_s: float = 5.0) -> dict | None:
    """GET and decode JSON. Returns None on any non-2xx or transport error."""
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if resp.status >= 300:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ConnectionError):
        return None
    except json.JSONDecodeError:
        return None


def fire_synthetic_request(cfg: SmokeConfig) -> tuple[bool, str]:
    """Hit the api endpoint with the correlation header.

    Returns (ok, detail) — `detail` is a short human-readable result line
    so the runner can print it in the FAIL summary without re-deriving it.
    """
    url = f"{cfg.api_url}{cfg.api_path}"
    req = urllib.request.Request(
        url,
        headers={
            "x-correlation-id": cfg.correlation_id,
            "User-Agent": "t030-obs-smoke/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            body = resp.read(256).decode("utf-8", errors="replace")
            if 200 <= resp.status < 300:
                return True, f"{resp.status} {body[:120]}"
            return False, f"unexpected status {resp.status}: {body[:120]}"
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code} from {url}: {e.reason}"
    except urllib.error.URLError as e:
        return False, f"transport error reaching {url}: {e.reason}"
    except TimeoutError:
        return False, f"timeout reaching {url} after 5s"


# ─────────────────────────────────────────────────────────────────────────
# Per-signal probes. Each returns (found: bool, detail: str). They MUST be
# safe to call repeatedly — every probe re-issues its own query against
# the backend.
# ─────────────────────────────────────────────────────────────────────────


def probe_tempo(cfg: SmokeConfig, t0_ns: int) -> tuple[bool, str]:
    """Search Tempo for any trace tagged with our correlation_id.

    Uses Tempo's TraceQL search endpoint. Window is [t0 - 5s, now].
    """
    start = (t0_ns // 1_000_000_000) - 5
    end = int(time.time()) + 5
    q = '{ .correlation_id="' + cfg.correlation_id + '" }'
    params = urllib.parse.urlencode({"q": q, "start": start, "end": end, "limit": 5})
    url = f"{cfg.tempo_url}/api/search?{params}"
    payload = _http_get_json(url)
    if payload is None:
        return False, f"Tempo unreachable or non-JSON at {url}"
    traces = payload.get("traces") or []
    if not traces:
        return False, f"no Tempo traces yet for correlation_id={cfg.correlation_id}"
    first = traces[0]
    return True, (
        f"Tempo trace {first.get('traceID', '?')} "
        f"(rootServiceName={first.get('rootServiceName', '?')}, "
        f"rootTraceName={first.get('rootTraceName', '?')})"
    )


def probe_loki(cfg: SmokeConfig, t0_ns: int) -> tuple[bool, str]:
    """Search Loki for a log line whose correlation_id label matches.

    Uses LogQL `{correlation_id="<id>"} | json` over a window starting 5s
    before t0 (Loki's clock skew is forgiving, but 5s of slack helps when
    Promtail batches).
    """
    start = t0_ns - 5_000_000_000
    end = time.time_ns() + 1_000_000_000
    query = '{correlation_id="' + cfg.correlation_id + '"}'
    params = urllib.parse.urlencode(
        {"query": query, "start": str(start), "end": str(end), "limit": "5", "direction": "backward"}
    )
    url = f"{cfg.loki_url}/loki/api/v1/query_range?{params}"
    payload = _http_get_json(url)
    if payload is None:
        return False, f"Loki unreachable or non-JSON at {url}"
    if payload.get("status") != "success":
        return False, f"Loki returned non-success status: {payload.get('status')!r}"
    streams = (payload.get("data") or {}).get("result") or []
    total_lines = sum(len(s.get("values") or []) for s in streams)
    if total_lines == 0:
        return False, f"no Loki lines yet for correlation_id={cfg.correlation_id}"
    first_stream = streams[0]
    labels = first_stream.get("stream") or {}
    return True, (
        f"Loki found {total_lines} line(s); first stream labels: "
        f"service={labels.get('service', '?')} level={labels.get('level', '?')}"
    )


def probe_prometheus(cfg: SmokeConfig, t0_ns: int) -> tuple[bool, str]:
    """Confirm Prometheus has scraped at least one new metric sample after t0.

    We query `<metric>{service="<service>"}` and check that the most recent
    sample's timestamp is >= t0 (i.e. there is a fresh scrape after our
    synthetic request landed). This is a softer correlation than Tempo/Loki
    — Prom does not natively label per-correlation_id and we deliberately do
    NOT use exemplars here (they would couple the test to the OTel exemplar
    pipeline). The signal we look for is "metrics are flowing post-request".
    """
    metric = cfg.metric_name
    query = f'{metric}{{service="{cfg.service_name}"}}'
    params = urllib.parse.urlencode({"query": query})
    url = f"{cfg.prom_url}/api/v1/query?{params}"
    payload = _http_get_json(url)
    if payload is None:
        return False, f"Prometheus unreachable or non-JSON at {url}"
    if payload.get("status") != "success":
        return False, f"Prometheus returned non-success status: {payload.get('status')!r}"
    result = (payload.get("data") or {}).get("result") or []
    if not result:
        return False, f"no Prometheus series yet for {query}"
    # `value` is [<unix-seconds>, "<sample>"]
    latest_ts_s = max(float(r["value"][0]) for r in result if r.get("value"))
    if latest_ts_s * 1_000_000_000 < t0_ns:
        return False, (
            f"Prometheus has stale samples for {metric}: "
            f"latest_ts={latest_ts_s:.3f}s, t0={t0_ns / 1e9:.3f}s"
        )
    return True, (
        f"Prometheus {metric} fresh sample at {latest_ts_s:.3f}s "
        f"(t0+{latest_ts_s - t0_ns / 1e9:.2f}s)"
    )


# ─────────────────────────────────────────────────────────────────────────
# Convergence loop
# ─────────────────────────────────────────────────────────────────────────


@dataclass
class SignalState:
    name: str
    probe: Callable[[SmokeConfig, int], tuple[bool, str]]
    found: bool = False
    detail: str = "(not yet probed)"
    found_at: float | None = None
    attempts: int = 0
    history: list[str] = field(default_factory=list)


def converge(cfg: SmokeConfig, t0_ns: int) -> tuple[bool, list[SignalState]]:
    """Poll every signal until all are found or the global timeout expires.

    Each signal is polled at most once per `poll_interval_s`. Once a signal
    is found we stop probing it (saves backend load on long runs).
    """
    signals = [
        SignalState(name="tempo", probe=probe_tempo),
        SignalState(name="loki", probe=probe_loki),
        SignalState(name="prom", probe=probe_prometheus),
    ]
    deadline = time.monotonic() + cfg.timeout_s

    while time.monotonic() < deadline:
        all_found = True
        for s in signals:
            if s.found:
                continue
            all_found = False
            s.attempts += 1
            ok, detail = s.probe(cfg, t0_ns)
            s.detail = detail
            s.history.append(detail)
            if ok:
                s.found = True
                s.found_at = time.monotonic()
        if all_found:
            return True, signals
        time.sleep(cfg.poll_interval_s)

    # Final pass after the deadline so the FAIL detail reflects the last
    # observed state, not a stale one from N seconds ago.
    for s in signals:
        if s.found:
            continue
        s.attempts += 1
        ok, detail = s.probe(cfg, t0_ns)
        s.detail = detail
        s.history.append(detail)
        if ok:
            s.found = True
            s.found_at = time.monotonic()

    return all(s.found for s in signals), signals


# ─────────────────────────────────────────────────────────────────────────
# Reporting
# ─────────────────────────────────────────────────────────────────────────


def _fmt_signal(s: SignalState, t_request: float) -> str:
    if s.found and s.found_at is not None:
        elapsed = s.found_at - t_request
        return f"  ✅ {s.name:<5} found in {elapsed:5.2f}s ({s.attempts} attempts) — {s.detail}"
    return f"  ❌ {s.name:<5} MISSING after {s.attempts} attempts — last: {s.detail}"


def _print_summary(cfg: SmokeConfig, ok: bool, signals: list[SignalState], t_request: float) -> None:
    print("=" * 72)
    print(f"T030 observability smoke test — correlation_id={cfg.correlation_id}")
    print(f"  api      = {cfg.api_url}{cfg.api_path}")
    print(f"  tempo    = {cfg.tempo_url}")
    print(f"  loki     = {cfg.loki_url}")
    print(f"  prom     = {cfg.prom_url}")
    print(f"  timeout  = {cfg.timeout_s:.1f}s, poll={cfg.poll_interval_s:.1f}s")
    print("-" * 72)
    for s in signals:
        print(_fmt_signal(s, t_request))
    print("-" * 72)
    if ok:
        print("RESULT: PASS — all three signals correlated.")
    else:
        missing = [s.name for s in signals if not s.found]
        print(f"RESULT: FAIL — missing: {', '.join(missing)}")
        print()
        print("Drill-in URLs (paste into a browser with cluster access):")
        cid = cfg.correlation_id
        print(
            "  Tempo: "
            f"{cfg.tempo_url}/api/search?q=" + urllib.parse.quote(f'{{ .correlation_id="{cid}" }}')
        )
        print(
            "  Loki:  "
            f"{cfg.loki_url}/loki/api/v1/query_range?query="
            + urllib.parse.quote(f'{{correlation_id="{cid}"}}')
        )
        print(
            "  Prom:  "
            f"{cfg.prom_url}/api/v1/query?query="
            + urllib.parse.quote(f'{cfg.metric_name}{{service="{cfg.service_name}"}}')
        )
    print("=" * 72)


# ─────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    try:
        cfg = parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as e:  # argparse uses SystemExit(2) on error
        return int(e.code) if isinstance(e.code, int) else 3

    print(f"[t030] firing synthetic request to {cfg.api_url}{cfg.api_path} ...")
    t_request_mono = time.monotonic()
    t0_ns = time.time_ns()
    ok, detail = fire_synthetic_request(cfg)
    if not ok:
        print(f"[t030] synthetic request FAILED: {detail}", file=sys.stderr)
        return 2
    print(f"[t030] synthetic request OK: {detail}")
    print(f"[t030] correlation_id={cfg.correlation_id}")
    print(f"[t030] polling Tempo + Loki + Prometheus (timeout={cfg.timeout_s:.1f}s) ...")

    converged, signals = converge(cfg, t0_ns)
    _print_summary(cfg, converged, signals, t_request_mono)
    return 0 if converged else 1


if __name__ == "__main__":  # pragma: no cover — CLI entry point
    sys.exit(main())
