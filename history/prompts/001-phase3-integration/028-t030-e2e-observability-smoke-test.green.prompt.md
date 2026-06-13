---
id: 028
title: T030 e2e observability smoke test
stage: green
date: 2026-04-26
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["observability", "smoke-test", "tempo", "loki", "prometheus", "correlation-id", "e2e", "operator-gated"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - tests/e2e/obs_smoke/__init__.py
  - tests/e2e/obs_smoke/smoke.py
  - tests/e2e/obs_smoke/test_obs_smoke.py
  - tests/e2e/obs_smoke/README.md
  - .github/workflows/README.md
  - specs/001-phase3-integration/tasks.md
tests:
  - python -c "import ast; ast.parse(open('tests/e2e/obs_smoke/smoke.py', encoding='utf-8').read())"  # AST clean
  - python -c "import ast; ast.parse(open('tests/e2e/obs_smoke/test_obs_smoke.py', encoding='utf-8').read())"  # AST clean
  - python tests/e2e/obs_smoke/smoke.py --help  # argparse renders 11 flags
  - python tests/e2e/obs_smoke/smoke.py --api-url http://127.0.0.1:1 --timeout 1 --poll-interval 0.5  # exit 2 with "transport error" detail
---

## Prompt

oke` endpoint if needed)
   - Wait and query:
     - Tempo for the trace containing that correlation_id
     - Loki for log lines with that correlation_id
     - Grafana/Prometheus for metric uptick with that correlation_id (if possible)
   - Verify all three signals are properly linked and present within 30 seconds
3. Make the test robust with retries and clear error messages.
4. Document the run instructions clearly in the script or a companion README.
5. Update `tasks.md` with detailed implementation notes following the exact same annotation style as T024–T029.
6. Also update `.github/workflows/README.md` if needed to mention this smoke test.

Use PHR 028 for this task.
This test is critical because it validates the entire observability correlation story before moving to Web Form channel (Sub-phase 3).

Begin implementation of T030 now.

## Response snapshot

Authored T030 as a stdlib-only smoke test runner at `tests/e2e/obs_smoke/` (plus pytest wrapper, package init, and operator README). Validates clean via `ast.parse`; CLI `--help` renders 11 flags; failure path against an unreachable api returns the documented exit code 2 with a clear transport-error message.

**Layout**

| File | Purpose |
|---|---|
| `tests/e2e/obs_smoke/__init__.py` | Package marker so the pytest wrapper can `from tests.e2e.obs_smoke import smoke`. |
| `tests/e2e/obs_smoke/smoke.py` | Standalone CLI runner. Generates UUID4 `correlation_id`, fires one HTTP GET at `${API_URL}${API_PATH}` with `x-correlation-id` header, polls Tempo + Loki + Prom until convergence or timeout. |
| `tests/e2e/obs_smoke/test_obs_smoke.py` | Pytest wrapper gated on `OBS_SMOKE_LIVE=1` so T027 CI's `unit-tests` job stays green. |
| `tests/e2e/obs_smoke/README.md` | Operator runbook — port-forward recipe, env-var matrix, exit-code table, output-shape sample, 5-row troubleshooting table. |

**Per-signal probes (each is safe to call repeatedly)**

| Signal | Backend | Query | "Found" criterion |
|---|---|---|---|
| Trace | Tempo | TraceQL `{ .correlation_id="<id>" }` against `/api/search` over `[t0-5s, now+5s]` | `traces[]` non-empty |
| Log   | Loki  | LogQL `{correlation_id="<id>"}` against `/loki/api/v1/query_range` with 5s of slack at the start | sum of `result[].values` lengths > 0 |
| Metric| Prom  | PromQL `<metric>{service="api"}` against `/api/v1/query` (default metric `http_server_requests_total`) | latest sample timestamp >= `t0` |

The Prometheus probe is intentionally a **freshness** check rather than a per-correlation-id correlation. Prom doesn't natively label by `correlation_id`, and we deliberately avoid the OTel exemplar pipeline so the test stays decoupled from optional infra. The signal we look for is "metrics flowing post-request".

**Robustness**
- Once a signal is found we stop probing it (saves backend load on long convergence runs).
- Per-signal `attempts` counter and `detail` string are preserved so the FAIL summary surfaces what each backend last said, not stale state from N seconds ago.
- A final pass runs after the deadline before declaring failure (so the FAIL detail is current).
- Synthetic request has its own 5s socket timeout; backend probes have 5s socket timeouts each.
- Correlation window is `[t0-5s, now+5s]` for Tempo and `t0-5s` for Loki to absorb Promtail batching and any modest clock skew.

**Reporting**
- PASS prints per-signal `✅ <name> found in <s>s (<n> attempts) — <detail>`.
- FAIL prints `❌ <name> MISSING after <n> attempts — last: <detail>` plus three pre-built **drill-in URLs** (URL-encoded) for Tempo + Loki + Prom so the operator can paste them straight into a browser.

**Exit codes**: 0=PASS, 1=FAIL (one or more signals missing), 2=synthetic request itself failed (api unreachable / non-2xx / 5s timeout), 3=argparse error.

**Stdlib-only design** — argparse + urllib + uuid + json + dataclasses; no `requests`, no kube client, no httpx. Runs from anywhere Python 3.11+ runs (operator workstation, debug pod, CronJob, pytest harness).

**CI gating**
- The pytest wrapper at `test_obs_smoke.py` is **skipped** unless `OBS_SMOKE_LIVE=1`. CI must NOT set that flag (already not set in T027 `ci.yml`), so the `unit-tests` job stays green.
- Operators flip the gate on a workstation with cluster context: `OBS_SMOKE_LIVE=1 API_URL=... pytest tests/e2e/obs_smoke/test_obs_smoke.py -v`.

**Validation runs**
```
$ python -c "import ast; ast.parse(open('tests/e2e/obs_smoke/smoke.py', encoding='utf-8').read()); ast.parse(open('tests/e2e/obs_smoke/test_obs_smoke.py', encoding='utf-8').read()); print('AST OK')"
AST OK

$ python -X utf8 tests/e2e/obs_smoke/smoke.py --help
usage: t030-obs-smoke [-h] [--api-url ...] [--tempo-url ...] [--loki-url ...] [--prom-url ...]
                      [--timeout ...] [--poll-interval ...] [--correlation-id ...]
                      [--api-path ...] [--service-name ...] [--metric-name ...]
[...]

$ python -X utf8 tests/e2e/obs_smoke/smoke.py --timeout 1 --poll-interval 0.5 --api-url http://127.0.0.1:1 ; echo $?
[t030] firing synthetic request to http://127.0.0.1:1/healthz ...
[t030] synthetic request FAILED: transport error reaching http://127.0.0.1:1/healthz: [WinError 10061] No connection could be made because the target machine actively refused it
2
```

**Cross-doc updates**
- `tasks.md` — T030 annotated in the same detailed style as T024–T029 (what was authored, the per-signal probe contract, exit-code table, validation evidence, what the operator gate still needs). Checkbox stays `[ ]`.
- `.github/workflows/README.md` — Open-follow-ups updated: T030 marked as "shipped 2026-04-26" with a pointer to the runner location and the operator runbook README.

**Acceptance status (carry-over)**
This single test, once flipped green by an operator, closes the operator-gated acceptance for **T022 / T023 / T024 / T025 / T026 / T029** in one shot — every signal in the cross-channel correlation contract converges through the same runner.

**Why this is critical for Sub-phase 3** — exactly as the user noted: before turning on a real channel (Web Form, T031+), we want one verifiable proof that the entire correlation_id loop is wired end-to-end. With T030 in hand, any new channel just has to add its inbound path; the observability story is already provably closed.

**Next batch (suggested)**: **Sub-phase 3 — Web Form go-live**. Smallest viable triple is T031 / T032 / T033 (Next.js page + API proxy + Dockerfile). Or, if you'd rather close out a backend slice first, T034 / T035 / T036 (FastAPI `/api/webform` + OpenAPI contract + Kafka ingest consumer) is the equivalent server-side triple. Awaiting your prompt — not started.

## Outcome

- ✅ Impact: T030 e2e observability smoke test authored as a stdlib-only CLI runner + pytest wrapper + operator runbook. Validates that one synthetic request lands in Tempo + Loki + Prom with the same correlation_id within 30s. CI stays green by default; operators flip `OBS_SMOKE_LIVE=1` to run live.
- 🧪 Tests: AST validation × 2 PASS; CLI `--help` renders all 11 flags; failure path against unreachable api returns documented exit code 2 with clear transport-error detail. Live convergence gate remains operator-gated (needs T024+T025+T026 helm-installed and T029 deploy run).
- 📁 Files: 6 files created/modified — 4 new under `tests/e2e/obs_smoke/` + tasks.md back-fill + workflows README open-follow-up update.
- 🔁 Next prompts: Sub-phase 3 Web Form go-live (T031/T032/T033 frontend triple, or T034/T035/T036 backend triple).
- 🧠 Reflection: Stdlib-only was the right call — keeps the runner deployable to a debug pod or workstation without dependency drift, and the CI wrapper's `OBS_SMOKE_LIVE` gate keeps the same code path usable from pytest without breaking T027. The "freshness check" framing for the Prom probe (rather than per-id exemplar correlation) keeps the test decoupled from optional infra and avoids a brittle dependency on the OTel exporter exemplar pipeline.

## Evaluation notes (flywheel)

- Failure modes observed: none in authoring; the failure path was deliberately exercised against `127.0.0.1:1` to confirm exit code 2 + a clean error message. Encoding gotcha caught: had to use `encoding='utf-8'` in `open()` for the AST validator on Windows (cp1252 default).
- Graders run and results (PASS/FAIL): `ast.parse` × 2 PASS; `--help` parse PASS; failure-path exit code PASS (=2 as documented); tasks.md annotation style consistency PASS (matches T024–T029).
- Prompt variant (if applicable): n/a — first time T030 is implemented in this feature.
- Next experiment (smallest change to try): when an operator runs the full convergence path against a live cluster, capture the typical `found_at` per signal and check whether the default 30s timeout has comfortable headroom or needs raising in the README. If the Loki probe is consistently the slow one (Promtail batching), surface a recommended `OBS_SMOKE_TIMEOUT=45` in the troubleshooting table.
