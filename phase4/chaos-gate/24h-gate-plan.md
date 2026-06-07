# 24-Hour Production Gate Plan

**Phase:** 4 — Staging Validation
**Owner:** Technical Lead
**Status:** 🔴 Not started (blocked on live staging cluster — Phase 4 P0)
**Maps to Phase 3 tasks:** T084–T090

---

## 1. Objective

Run the full Phase 3 platform on the live `crm-staging` cluster under
representative load for **24 continuous hours**, inject scheduled chaos, and
prove the system holds its SLOs and recovers from failure without human-driven
data loss. Passing this gate is the precondition for any production promotion.

## 2. Entry Criteria (must all be ✅ before clock starts)

- [ ] Staging cluster live and healthy (Phase 4 P0 — see roadmap)
- [ ] All 6 services deployed via `phase4/staging/deploy.sh`
- [ ] Migrations 001–007 applied and verified on staging DB
- [ ] Real external accounts wired (Gmail / Twilio / OpenAI) — Phase 3 T003
- [ ] Observability green: Prometheus scraping `/metrics`, dashboards live
- [ ] `../../docs/24h-preflight-checklist.md` 100% complete
- [ ] On-call schedule published (`../../docs/24h-oncall-schedule.md`)
- [ ] Rollback rehearsed once (`phase4/staging/rollback.sh`)

## 3. Success Criteria (the gate)

| # | Criterion                              | Target                          | Source                    |
|---|----------------------------------------|---------------------------------|---------------------------|
| 1 | API availability                       | ≥ 99.5% over 24h                | `/readyz`, Prometheus     |
| 2 | API p95 latency                        | ≤ 300 ms                        | Prometheus histogram      |
| 3 | Message processing (Kafka → DB)        | 0 lost messages                 | processed_messages audit  |
| 4 | Dedup correctness                      | 0 duplicate writes              | DB unique constraint      |
| 5 | PII at rest                            | 100% ciphertext (no plaintext)  | DB column inspection      |
| 6 | DLQ drain                              | DLQ returns to 0 after recovery | DLQ handler metrics       |
| 7 | Chaos recovery                         | Every scenario auto-recovers    | scenario runbooks         |
| 8 | Error budget                           | No unrecovered SLO breach       | Grafana alerts            |
| 9 | No PII in logs                         | 0 leaks                         | log scan                  |
| 10| Secret rotation survives               | No outage on rotation           | secret_rotation_log       |
| 11| 24h continuous uptime                  | Clock not reset                 | gate-results.md           |

> Any unrecovered breach resets the clock. Fix → re-enter at §2.

## 4. Timeline (24h window)

| Hour    | Activity                                                  |
|---------|----------------------------------------------------------|
| T+00:00 | Start load (`../testing/`), confirm steady state         |
| T+02:00 | **Scenario 1** — API pod kill (`scenarios/pod-kill.md`)  |
| T+05:00 | **Scenario 2** — Kafka broker loss                       |
| T+09:00 | **Scenario 3** — DB connection saturation / failover     |
| T+13:00 | **Scenario 4** — Downstream API (OpenAI) timeout/5xx     |
| T+17:00 | **Scenario 5** — Secret rotation under load              |
| T+20:00 | **Scenario 6** — Network partition / DLQ flood + drain   |
| T+22:00 | Quiet observation window (no injection)                  |
| T+24:00 | Freeze metrics, fill `gate-results.md`, verdict          |

## 5. Roles

- **Gate Lead (Technical Lead):** owns go/no-go verdict.
- **On-call Engineer:** executes scenarios, drives recovery.
- **Observer:** records metrics into `gate-results.md`.

## 6. Exit / Sign-off

- [ ] All 11 success criteria ✅
- [ ] `gate-results.md` complete with metric snapshots
- [ ] Retro updated (`../../docs/phase3-retrospective.md`)
- [ ] Verdict recorded in `../docs/phase4-roadmap.md` → P0 closed

**Verdict:** ☐ PASS ☐ FAIL — _____________ (Gate Lead, date)
