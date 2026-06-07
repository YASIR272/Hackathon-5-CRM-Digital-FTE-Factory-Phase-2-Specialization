# Phase 4 — Kickoff Checklist

**Owner:** Technical Lead · **Created:** 2026-06-06 · **Status:** 🟡 Ready to execute

A single operator-facing checklist. Work top-to-bottom. Each item is a real
command or a clear gate. **Day 1 does not start until the cluster exists.**

---

## ⬛ Pre-Day-1 — can be done NOW (no cluster needed)

- [ ] Validate manifests offline:
      `KUBECONFIG=/nonexistent ./phase4/staging/deploy.sh --dry-run`
      → expect **39 resources render**, OFFLINE dry-run complete.
- [ ] Lint scripts: `bash -n phase4/staging/deploy.sh && bash -n phase4/testing/e2e-smoke.sh`
- [ ] Review `phase4/staging/values-staging.yaml` — confirm hosts, replicas, secret paths.
- [ ] Confirm all 6 chaos scenarios read sensibly: `phase4/chaos-gate/24h-scenarios/`
- [ ] Publish on-call schedule: `docs/24h-oncall-schedule.md`

## ⬛ Day 1 — Cluster up (Owner: DevOps/Infra) · P0

- [ ] `crm-staging` cluster provisioned and `kubectl cluster-info` reachable.
- [ ] ESO + ClusterSecretStore applied; AWS Secrets Manager access verified.
- [ ] Dry-run against the live cluster: `./phase4/staging/deploy.sh --dry-run`
- [ ] Deploy: `./phase4/staging/deploy.sh` → confirm **context + namespace** at prompt.
- [ ] **Exit:** all 7 deployments created; pods scheduling.

## ⬛ Day 2 — Kafka spike (Owner: Backend) · P0

- [ ] Run scenario 02 **pre-check**: producer → consumer → DB on staging.
- [ ] **Exit:** `02-kafka-broker-loss.md` pre-check passes (Phase 3 open finding closed).

## ⬛ Day 3 — Real accounts + smoke (Owner: Backend + DevOps) · P0

- [ ] Wire Gmail / Twilio / OpenAI secrets (`crm/staging/*` paths) — Phase 3 T003.
- [ ] Re-deploy: `./phase4/staging/deploy.sh`
- [ ] Smoke: `./phase4/testing/e2e-smoke.sh --pf --ns crm-staging`
- [ ] **Exit:** smoke **10/10 green**.

## ⬛ Day 4 — E2E + load prep (Owner: QA/SRE) · P1

- [ ] Automate full E2E under `phase4/testing/e2e/`.
- [ ] Author load/soak profile under `phase4/testing/load/`.
- [ ] **Exit:** E2E passes; load profile holds steady state.

## ⬛ Day 5 — Dress rehearsal (Owner: Tech Lead + on-call) · P1

- [ ] 4–6h live traffic; dry-run scenarios 01 + 02.
- [ ] **Exit:** 0 data loss; scenarios auto-recover. **If not → fix, do NOT start gate.**

## ⬛ Day 6 — Start 24h gate (Owner: on-call, Tech Lead = Gate Lead) · P2

- [ ] Entry criteria in `chaos-gate/24h-gate-plan.md` §2 all ✅.
- [ ] Start clock; inject scenarios on schedule (§4).
- [ ] Record into `chaos-gate/gate-results.md`.
- [ ] **Exit:** clock reaches T+24 with no unrecovered breach.

## ⬛ Day 7 — Verdict + sign-off (Owner: Tech Lead) · P2

- [ ] All **11/11** gate criteria PASS.
- [ ] Fill retro (`docs/phase3-retrospective.md`) with real numbers.
- [ ] Record verdict in `docs/signoff.md` and `docs/phase4-roadmap.md`.

---

## 🔴 Rollback (any time smoke or a deploy is unhealthy)

```bash
./phase4/staging/rollback.sh          # all services, previous revision
./phase4/staging/rollback.sh api      # single service
```

## Buffer reminder

Honest plan = **7–9 days**. Budget +1–2 days for **one gate reset**. A Day-6
breach means fix → restart the clock; that is expected, not failure.
