# Phase 4 Roadmap — Staging Deployment & Production Gate

**Owner:** Technical Lead
**Created:** 2026-06-06
**Status:** 🟢 **Local Validation COMPLETE (2026-06-13) — 82/100, project closed on local Kind**
**Predecessor:** Phase 3 Integration (BUILD-COMPLETE)
**Closure:** see `../../docs/PROJECT-CLOSURE-REPORT.md`. Remaining 18 pts = real EKS + 24h gate.

---

## 1. Phase 3 Status — Honest Summary

Phase 3 is **build-complete, not done.** Here is the unvarnished state.

### ✅ What is genuinely finished

- **All code written and parsing** — 6 services (~15k LOC), all syntax-clean.
- **282 unit/integration tests passing** (2 skipped). Real coverage, run locally.
- **Database fully migrated** — migrations 001–007 applied and verified
  (dedup, checkpoints, audit, PII access log, identity resolution, PII encryption).
- **PII encryption proven** — ciphertext-at-rest verified on a live Kind cluster;
  fingerprint dedup returns 409 as designed.
- **Health probes live** — `/livez`, `/readyz`, `/metrics` deployed and verified.
- **K8s manifests render** — base + staging/prod/local overlays pass
  `kubectl kustomize`.
- **Local validation tooling** — smoke + full-test scripts, documented.

### ⚠️ What is NOT done (the honest part)

**Score: 80/100. The missing 20 points are all operational, and none are cosmetic.**

- ❌ **No live staging cluster.** Everything proven so far is on local Kind.
- ❌ **No real external accounts wired** in a deployed environment (Gmail / Twilio / OpenAI — Phase 3 T003).
- ❌ **No multi-hour live traffic test** (dress rehearsals T079–T081 never run against live infra).
- ❌ **24-hour production gate never executed** (T084–T090).
- ❌ **Kafka was unreachable in-cluster** in the last local batch — a known open finding.
- ⚠️ **Retro is a template**, not filled — real numbers pending the gate.

### The honest one-liner

> We have a system that is *correct on a laptop*. We have **not** proven it
> *survives on staging under load and failure*. Phase 4 closes exactly that gap.

---

## 2. Phase 4 Objective

Take the build-complete platform from **local Kind → live staging → through the
24-hour production gate**, producing a defensible go/no-go for production.

**Definition of Done (high level):**
1. System deployed and stable on live `crm-staging`.
2. Real external integrations exercised end-to-end.
3. E2E smoke + load suites green.
4. 24-hour chaos gate **passed** with all 11 criteria.
5. Sign-off recorded.

---

## 3. Priorities & Work Breakdown

| Priority | Workstream                  | Outcome                                            | Phase 3 link      |
|----------|-----------------------------|----------------------------------------------------|-------------------|
| **P0**   | Live staging cluster        | `crm-staging` up, 6 services deployed & healthy    | T002              |
| **P0**   | Fix Kafka in-cluster        | Producer↔consumer↔DB path works on staging         | open finding      |
| **P0**   | Real external accounts      | Gmail / Twilio / OpenAI wired in staging           | T003              |
| **P1**   | E2E + smoke suite           | `testing/e2e-smoke.md` automated & green           | new               |
| **P1**   | Dress rehearsals            | Multi-hour live traffic, no data loss              | T079–T081         |
| **P1**   | Load/soak profiles          | Reproducible traffic to feed the gate              | new               |
| **P2**   | 24-hour production gate      | All 11 criteria pass                               | T084–T090         |
| **P2**   | Retro + sign-off            | Real numbers, verdict recorded                     | T091+, closeout   |

---

## 4. Concrete 7-Day Timeline

Start date assumed **Day 1 = staging cluster available**. If the cluster slips,
the whole schedule shifts — Day 1 does not begin until P0 infra exists.

> **Operator checklist:** [`phase4-kickoff-checklist.md`](phase4-kickoff-checklist.md)
> — the runnable, command-by-command version of this table.

| Day | Pri | Concrete tasks                                                                 | Owner               | Exit signal (gate to next day)                  |
|-----|-----|--------------------------------------------------------------------------------|---------------------|-------------------------------------------------|
| **1** | P0 | Stand up `crm-staging`; apply secrets/ESO; `deploy.sh --dry-run` then deploy   | **DevOps/Infra**    | All 7 deployments created; pods scheduling       |
| **2** | P0 | **Kafka spike** — prove producer→consumer→DB on staging (Phase 3 open finding) | **Backend**         | `02-kafka-broker-loss.md` pre-check passes       |
| **3** | P0 | Wire real accounts (Gmail/Twilio/OpenAI); rerun deploy; run smoke              | **Backend + DevOps**| `e2e-smoke.sh` 10/10 green                        |
| **4** | P1 | Automate E2E suite + author load/soak profile; first short load run            | **QA/SRE**          | E2E passes; load profile holds steady state      |
| **5** | P1 | **Dress rehearsal** — 4–6h live traffic, dry-run scenarios 01+02              | **Tech Lead + on-call** | 0 data loss; scenarios auto-recover           |
| **6** | P2 | **Start 24h gate** (T+00 → T+24); inject scenarios on schedule                  | **on-call** (Lead=Gate Lead) | Clock reaches T+24, no unrecovered breach  |
| **7** | P2 | Finish gate, record verdict, fill retro, write sign-off                        | **Tech Lead**       | 11/11 criteria PASS; sign-off recorded            |

> **Day 5 is the early-warning system.** If the dress rehearsal surfaces data
> loss or a non-recovering scenario, do **not** start the gate on Day 6 — fix
> first. A failed gate costs a full day to reset.

### Critical path & buffer

- **Critical path:** Day 1 → 2 → 3 are strictly sequential (cluster → Kafka →
  accounts). Nothing downstream is real until smoke is green on Day 3.
- **Buffer:** the 7 days assume a **first-attempt gate pass**. Budget **+1–2
  days** for one gate reset (Day 6 breach → fix → restart). The honest plan is
  **7–9 days**, not 7.
- **Parallelizable:** Day 4 E2E automation can start during Day 2–3 if a second
  engineer is available — it only needs the API reachable, not the full gate.

---

## 5. Risks (top 3)

1. **Cluster/account procurement slips** → P0 blocks everything. *Mitigation:*
   start procurement day 1; nothing downstream is unblocked without it.
2. **Kafka in-cluster issue is deeper than config** → could delay the gate.
   *Mitigation:* spike it first in Week 1, isolated from other work.
3. **Gate fails on a real SLO breach** → clock resets, timeline slips.
   *Mitigation:* dress rehearsals in Week 2 are the dry run; treat their results
   as the early-warning system.

---

## 6. Tracking

- This roadmap owns priority ordering (P0/P1/P2).
- Gate verdict lands in `../chaos-gate/24h-gate-plan.md` and is mirrored here.
- Status snapshots: `status/` (dated, append-only).
- Final sign-off: `signoff.md`.
