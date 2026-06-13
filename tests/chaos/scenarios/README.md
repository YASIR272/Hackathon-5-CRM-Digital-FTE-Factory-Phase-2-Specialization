# 24-Hour Chaos Gate — Scenario Schedule (T086)

This directory codifies the **planned chaos events** for the Phase 3 24-hour
production gate (M6) and the runner that drives them.

| File | Purpose |
|------|---------|
| `24h_plan.yaml` | Declarative schedule: what fires, when, with which injector + exact CLI. |
| `run_plan.py` | Validates the schedule, rehearses it on a scaled clock, and (operator-gated) fires it live. |

## The plan

Per `tasks.md` T086, the 24-hour gate runs:

- **Continuous** pod-kill (every 5 min) + API-throttle (OpenAI latency, re-applied every 10 min) for the full 24h.
- **Rolling restart** of stateful consumers at **T+12h** (Kafka partition + operator `kubectl rollout restart`).
- **Secret rotation** at **T+18h** (SIGHUP + short-lived-token paths; asserts SC-018 zero auth failures).

Each event names the on-disk injector under `tests/chaos/injectors/` and the exact
command to run. The runner is a dumb executor — it never invents flags; the schedule
file is the single source of truth.

## Validate (CI-safe, no cluster)

```bash
python tests/chaos/scenarios/run_plan.py --validate
```

Checks structure, Go-style durations (`12h`, `30m`, `90s`), that no event is
scheduled past the 24h horizon, and that **every named injector exists on disk**.
Exit `0` = valid, `1` = problems listed.

## Dry run (rehearse timing without firing)

The T086 acceptance is "events fire exactly on time during a 15-min dry run."
`--speedup 96` compresses 24h into 15 minutes:

```bash
python tests/chaos/scenarios/run_plan.py --dry-run --speedup 96
```

Each event prints a `WOULD FIRE` line at its scaled offset; nothing touches the
cluster. Use a larger speedup (e.g. `--speedup 5760` → 24h in ~15s) for a fast
local smoke of the ordering.

## Live run (operator-gated — T088)

```bash
python tests/chaos/scenarios/run_plan.py --enable --namespace staging-24h
```

Refuses to run without `--enable` (exit `2`). Fires each injector's documented
command at its real offset via subprocess. This is the 24-hour execution and is
owned by the on-call rotation (`docs/24h-oncall-schedule.md`), not CI.

## Status

`24h_plan.yaml` + `run_plan.py` are **authored and locally validated** (validation
+ scaled dry-run both pass). The **live 24h execution** (T088) is operator-gated and
requires the `staging-24h` environment (T084) + the on-call rotation (T087).
