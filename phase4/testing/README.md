# phase4/testing

The **live** test layer for Phase 4. Phase 3 already delivers 282 passing
unit/integration tests (under `../../tests/` and per-service dirs). This folder
adds what only a deployed environment can exercise: end-to-end channel flows and
load/soak tests.

## What lives here

| File / dir          | Purpose                                                          |
|---------------------|------------------------------------------------------------------|
| `e2e-smoke.md`      | Definition of the post-deploy smoke suite (fast, blocking)       |
| `e2e/`              | Full end-to-end scenario scripts (real channels → DB assertions) |
| `load/`             | Load + soak profiles used to drive the 24h gate                  |
| `results/`          | Captured runs (latency histograms, throughput, error rates)      |

## Test tiers

1. **Smoke** (`e2e-smoke.md`) — minutes, runs after every deploy. Blocking.
2. **E2E** (`e2e/`) — full channel round-trips with real external accounts.
3. **Load/soak** (`load/`) — sustained traffic that feeds the `chaos-gate/`
   24h window.

## Conventions

- E2E tests assert on **observable state** (DB rows, metrics, DLQ depth), not
  log strings.
- Load profiles are **versioned** so gate runs are reproducible.
- No real PII in fixtures — use synthetic identities; the platform encrypts at
  rest regardless.
- Every run drops a summary into `results/` with the commit SHA + image digest.
