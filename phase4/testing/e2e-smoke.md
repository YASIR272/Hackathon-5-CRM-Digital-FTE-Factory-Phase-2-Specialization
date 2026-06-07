# E2E Smoke Suite

**Phase:** 4 — Staging
**Type:** Fast, blocking, post-deploy gate
**Target:** Run after every `phase4/staging/deploy.sh`; must pass before the
deploy is considered live.

---

## Purpose

A minutes-long suite that proves the deployed system is **wired correctly**
end-to-end before any heavier E2E or load testing begins. If smoke fails, the
deploy is rolled back — no exceptions.

## Preconditions

- Deploy completed; all pods `Ready`.
- `/livez` and `/readyz` return 200 on the API.
- Migrations 001–007 verified on the target DB.

## Smoke Checks

| # | Check                          | Action                                              | Pass condition                                  |
|---|--------------------------------|-----------------------------------------------------|-------------------------------------------------|
| 1 | API liveness                   | `GET /livez`                                        | 200                                             |
| 2 | API readiness                  | `GET /readyz`                                        | 200 (DB reachable)                              |
| 3 | Metrics exposed                | `GET /metrics`                                       | 200, Prometheus format                          |
| 4 | DB write path                  | Create a customer via API                            | 201; row present                                |
| 5 | PII encrypted at rest          | Inspect the new row's PII columns                    | Ciphertext, no plaintext                        |
| 6 | Dedup / fingerprint            | Re-submit the same identity                           | 409 (no duplicate write)                        |
| 7 | Web form ingress               | Submit a web-form lead                                | Accepted; event produced                        |
| 8 | Kafka → consumer → DB          | Trace one message end-to-end                          | Row in `processed_messages`                     |
| 9 | DLQ baseline                   | Read DLQ depth                                        | 0 at rest                                       |
|10 | No PII in logs                 | Scan recent pod logs                                  | 0 matches                                       |

## Execution

```bash
# Placeholder — implement as phase4/testing/e2e/smoke.sh
./phase4/testing/e2e/smoke.sh --env staging
```

## On failure

1. Capture failing check output into `results/`.
2. Run `phase4/staging/rollback.sh`.
3. File the failure against the relevant Phase 4 roadmap item.
4. Do **not** proceed to the 24h gate until smoke is green.

## Exit

- [ ] All 10 checks pass
- [ ] Summary written to `results/smoke-<sha>.md`
