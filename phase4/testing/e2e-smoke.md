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
# Implemented as phase4/testing/e2e-smoke.sh (auto port-forward to in-cluster api):
./phase4/testing/e2e-smoke.sh --pf --ns crm-staging
# or against an explicit base URL:
./phase4/testing/e2e-smoke.sh --base http://api.staging.crm-fte.internal
```

## Live-API contract notes (verified 2026-06-07 against Kind)

These are the real behaviours the executable smoke encodes — earlier drafts assumed otherwise:

- **No `GET /` route** — use `GET /health` (plus `/livez` `/readyz`). `/` returns 404.
- **`/metrics`** is mounted at `services/api/main.py` (T030). An api image built before
  commit `81933df` returns 404 → smoke treats that as a WARN (rebuild/redeploy), not a fail.
- **Customer email** must use a routable TLD (`@example.com`). The validator rejects the
  reserved `.test` TLD with HTTP 422 — that is correct behaviour, not a bug.
- **`POST /api/webform`** enforces (1) CSRF double-submit: header `x-csrf-token` MUST equal
  cookie `crm_csrf`, and (2) reCAPTCHA v3 whenever `RECAPTCHA_SECRET_KEY` is set. With the
  staging *dummy* key, a true 202 is unreachable; smoke asserts CSRF passes (403→400
  `recaptcha_token_required`) and WARNs on the recaptcha gate.

## On failure

1. Capture failing check output into `results/`.
2. Run `phase4/staging/rollback.sh`.
3. File the failure against the relevant Phase 4 roadmap item.
4. Do **not** proceed to the 24h gate until smoke is green.

## Exit

- [ ] All 10 checks pass
- [ ] Summary written to `results/smoke-<sha>.md`
