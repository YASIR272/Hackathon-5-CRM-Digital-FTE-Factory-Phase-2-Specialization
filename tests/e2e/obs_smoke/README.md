# T030 — End-to-end observability smoke test

A single Python runner (`smoke.py`) that closes the operator-gated acceptance
for T022/T023/T024/T025/T026 in one shot, plus a pytest wrapper
(`test_obs_smoke.py`) for CI / local runs.

## What it proves

> A single synthetic request must produce a complete trace in Tempo, a
> correlated log line in Loki, and a metric uptick in Prometheus, all
> linkable through the same `correlation_id`, within 30 seconds.

The runner generates a fresh UUID4 `correlation_id`, fires one HTTP request
at the api `/healthz` endpoint with `x-correlation-id: <uuid>`, then polls
all three observability backends until each catches up:

| Signal | Backend | Query | What "found" means |
|---|---|---|---|
| Trace | Tempo | TraceQL `{ .correlation_id="<id>" }` | At least one trace tagged with our id |
| Log   | Loki  | LogQL `{correlation_id="<id>"}` | At least one log line with the id label |
| Metric| Prom  | `<metric>{service="api"}` | A scrape sample timestamped after `t0` |

The Prometheus check is intentionally a **freshness** check, not a per-id
correlation. Prom does not natively label by `correlation_id`, and we
deliberately avoid the OTel exemplar pipeline so the test stays decoupled
from optional infra. The signal we look for is "metrics flowing post-request".

## How to run it

### Against a live staging cluster

The runner only needs HTTP reachability — no kube client libs. Easiest path
is a stack of port-forwards on a workstation that has cluster context:

```sh
# One terminal per port-forward:
kubectl -n crm-staging port-forward    svc/api          8080:http
kubectl -n monitoring  port-forward    svc/tempo-query  3200:3200
kubectl -n monitoring  port-forward    svc/loki-gateway 3100:80
kubectl -n monitoring  port-forward    svc/prometheus-kube-prometheus-prometheus 9090:9090

# Then in a fresh terminal:
python tests/e2e/obs_smoke/smoke.py
```

Or pass explicit URLs (helpful when targeting an in-cluster runner pod that
can resolve service DNS directly):

```sh
python tests/e2e/obs_smoke/smoke.py \
  --api-url    http://api.crm-staging \
  --tempo-url  http://tempo-query.monitoring:3200 \
  --loki-url   http://loki-gateway.monitoring \
  --prom-url   http://prometheus-kube-prometheus-prometheus.monitoring:9090
```

### Via pytest

The pytest wrapper is **skipped** unless `OBS_SMOKE_LIVE=1`, so CI's
`unit-tests` job (T027) stays green when it can't reach staging:

```sh
OBS_SMOKE_LIVE=1 \
  API_URL=http://localhost:8080 \
  TEMPO_URL=http://localhost:3200 \
  LOKI_URL=http://localhost:3100 \
  PROM_URL=http://localhost:9090 \
  pytest tests/e2e/obs_smoke/test_obs_smoke.py -v
```

## Tunables

All flags accept an env-var fallback so the same invocation works from a
shell, a CronJob, or a pytest run:

| Flag | Env | Default | Purpose |
|---|---|---|---|
| `--api-url` | `API_URL` | `http://localhost:8080` | Base URL of the api service. |
| `--tempo-url` | `TEMPO_URL` | `http://localhost:3200` | Tempo query API. |
| `--loki-url` | `LOKI_URL` | `http://localhost:3100` | Loki query API. |
| `--prom-url` | `PROM_URL` | `http://localhost:9090` | Prometheus query API. |
| `--timeout` | `OBS_SMOKE_TIMEOUT` | `30` | Total time to wait for convergence. |
| `--poll-interval` | `OBS_SMOKE_POLL` | `2` | Per-signal poll backoff. |
| `--correlation-id` | `OBS_SMOKE_CID` | random UUID4 | Pre-bake an id (rare; useful for replay debugging). |
| `--api-path` | `API_PATH` | `/healthz` | Endpoint to hit. |
| `--service-name` | `OBS_SMOKE_SERVICE` | `api` | OTel `service.name` to expect. |
| `--metric-name` | `OBS_SMOKE_METRIC` | `http_server_requests_total` | Prom metric to freshness-check. |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | All three signals correlated within the timeout. |
| 1 | One or more signals missing. Drill-in URLs printed per backend. |
| 2 | The synthetic request itself failed (api unreachable, non-2xx, timeout). |
| 3 | Argparse / config error. |

## Output shape

PASS run:

```
[t030] firing synthetic request to http://localhost:8080/healthz ...
[t030] synthetic request OK: 200 {"status":"healthy",...}
[t030] correlation_id=8d3e2c5a-7b21-4a02-9c14-8f7c0a1b2c3d
[t030] polling Tempo + Loki + Prometheus (timeout=30.0s) ...
========================================================================
T030 observability smoke test — correlation_id=8d3e2c5a-...
  api      = http://localhost:8080/healthz
  tempo    = http://localhost:3200
  loki     = http://localhost:3100
  prom     = http://localhost:9090
  timeout  = 30.0s, poll=2.0s
------------------------------------------------------------------------
  ✅ tempo found in  4.21s (3 attempts) — Tempo trace 4f9... (rootServiceName=api, rootTraceName=GET /healthz)
  ✅ loki  found in  6.47s (4 attempts) — Loki found 1 line(s); first stream labels: service=api level=INFO
  ✅ prom  found in  8.92s (5 attempts) — Prometheus http_server_requests_total fresh sample at 1714082391.421s (t0+8.92s)
------------------------------------------------------------------------
RESULT: PASS — all three signals correlated.
========================================================================
```

FAIL run prints per-signal MISSING lines with the last observed detail
plus three drill-in URLs you can paste into a browser to debug each
backend independently.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `synthetic request FAILED: transport error` | api port-forward not up, or pod not ready | `kubectl -n crm-staging get pods` then re-establish PF |
| Tempo missing only | OTel exporter pointed at the wrong endpoint, or service-name mismatch | `kubectl logs deploy/api` for OTLP errors; check `OTEL_EXPORTER_OTLP_ENDPOINT` |
| Loki missing only | Promtail pipeline didn't lift `correlation_id` to a label | confirm `observability/loki/promtail-values.yaml` pipeline is applied (`helm get values promtail -n monitoring`) |
| Prom missing only | metric name doesn't match what the instrumentation emits | run `curl :8080/metrics \| head` from inside the api pod and pass `--metric-name <whatever-it-actually-is>` |
| All three missing | clock skew between runner and cluster > 5s | the test pads `t0` by 5s on each side; if skew is worse, bump with `--timeout 60` and investigate cluster time sync |

## Why this is a CLI runner, not just a pytest test

- **Operators run it in incident response**, not just CI. A standalone
  `python smoke.py` invocation prints drill-in URLs immediately — no
  `pytest` boilerplate noise.
- **CI runs (T027) deliberately don't have cluster access.** The pytest
  wrapper skips by default; the `OBS_SMOKE_LIVE=1` env flag is the explicit
  gate to flip in a workstation or post-deploy verification job.
- **Stdlib only** (urllib + argparse + json + uuid). No `requests`,
  no kube client. Runs from anywhere Python 3.11+ runs, including a
  bare debug pod.

## Acceptance for T030

- ✅ Authored: 2026-04-26 — the runner + pytest wrapper + this README.
- 🟡 Operator-gated: the live "all three signals within 30s" gate needs
  T024/T025/T026 helm-installed and T029 deploy run. Once flipped green,
  the same checkbox closes the operator-gated acceptance for T022/T023/
  T024/T025/T026 in a single shot.
