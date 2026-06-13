# Phase 4 — Kickoff Checklist

**Owner:** Technical Lead · **Created:** 2026-06-06 · **Status:** 🟢 **Local Validation
COMPLETE (2026-06-13) — 82/100, closed on local Kind**

> **Closure note.** Everything provable on local Kind is **DONE and green** (Day-0
> fixes shipped + proven; smoke 7/7; local-validation 46/0/1; 291 tests). The
> Day-1→Day-5 plan below is **carried forward** — it needs a real EKS cluster this
> engagement never had. Full write-up: `../../docs/PROJECT-CLOSURE-REPORT.md`.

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

### ✅ Verified on local Kind — 2026-06-13 (de-risks Day 1/3, not a substitute)

Live E2E smoke ran **GREEN: 7 pass / 0 fail / 1 warn** against the running API via
the real `e2e-smoke.sh --pf` path (`phase4/testing/results/smoke-20260613T224509Z.log`).
Proven now:

- [x] **`e2e-smoke.sh --pf` itself is proven** — host kubectl restored via
      `kind export kubeconfig --name crm-phase3`; the auto port-forward path works
      end-to-end (no more `docker exec` workaround).
- [x] Health trio live: `GET /livez` `/readyz` `/health` → 200, DB reachable.
- [x] **`GET /metrics` → 200 Prometheus format** — the 2026-06-07 404 WARN is
      **CLEARED**; the deployed image now carries the metrics mount (commit `81933df`).
- [x] Customers write path: `POST /customers/` persists; `GET /customers/` reads it back.
- [x] **PII ciphertext-at-rest re-proven** — `name_enc` starts `c30d0407…` (PGP sym
      header) and plaintext `name` is NULL for the smoke-created row.
- [x] Web-form CSRF double-submit wired (header `x-csrf-token` == cookie `crm_csrf`).
- [x] `deploy.sh --dry-run` renders offline; `--verify-only` mode confirmed.

**One warning remains — a real Day-3 prerequisite, not a test bug:**

- ⚠️ `POST /api/webform` → 400 `recaptcha_token_required` (staging dummy key).
      **Set a real `RECAPTCHA_SECRET_KEY` or a documented test-bypass** to reach 202.

**🔴 NEW finding (2026-06-13) — DB schema is NOT auto-applied on a fresh PVC.**
After a Docker/cluster restart the Bitnami postgres came up with an **empty database**
(no tables, no `pgcrypto`), so `POST /customers/` returned a bare
`500 {"detail":"Internal server error"}` while `/readyz` still showed 200 — because
`/readyz` only pings the *connection*, not the *schema*. Recovery today was manual:
applied `database/schema.sql` + `migrations/002→007` via `psql`. **The `crm-staging`
namespace has no migration runner** — only the `staging-24h` overlay ships
`gate-bootstrap` (`deployments/k8s/overlays/staging-24h/bootstrap-job.yaml`).
→ This is now a hard **Day 1 Prerequisite** (see below). The smoke script prints a
schema-missing hint on this exact failure.

**Also fixed today:** postgres was crash-looping (18 restarts) because its liveness
probe (~90s) killed it mid crash-recovery `fsync`. Added a **`startupProbe`**
(`failureThreshold:60`, ~10 min headroom) to the `postgresql` StatefulSet so recovery
can finish before liveness takes over. **This patch is live-only — fold it into the
postgres manifest** (`deployments/k8s/postgres-statefulset.yaml`) so it survives redeploy.

## 🟦 Day 1 Prerequisites for Real `crm-staging` (read BEFORE deploying)

These are the gaps the 2026-06-13 local dry-run exposed. Each one would have
silently broken a real staging bring-up. Clear them in order — they are cheap now
and expensive at T-0 of the gate.

**P0 — schema must be applied to a fresh DB (the big one). ✅ DONE 2026-06-13.**
A brand-new Postgres PVC is **empty**: no tables, no `pgcrypto`. The API boots and
`/readyz` goes green (it only checks the *connection*), but the first write 500s
with `relation "customers" does not exist`.
- [x] **Migration `Job` wired into the staging overlay** —
      `deployments/k8s/overlays/staging/migrate-job.yaml` + `sql/run-migrations.sh`,
      SQL vendored under `overlays/staging/sql/` (kustomize load-restrictor forbids
      reading `database/` from the overlay; drift guarded by
      `scripts/check-staging-sql-drift.sh`).
- [x] Applies `schema.sql` **then** `002..007` in ascending order, **idempotently**
      (skips if `customers` exists — also fixes a latent bug in the `staging-24h`
      script, which applied migrations but never `schema.sql`).
- [x] **Proven live on Kind:** fresh-init against an empty probe DB → **10 tables,
      `pgcrypto=1`**; re-run against the live DB → clean **no-op skip**.

**P0 — Postgres must survive an unclean restart. ✅ DONE 2026-06-13.**
After a node/Docker restart, crash-recovery `fsync` can exceed the liveness window
(~90s) and the pod restart-loops forever.
- [x] `startupProbe` (`failureThreshold:60`, `period:10s` → ~10 min headroom)
      folded into **`deployments/helm/postgres-values.yaml`** (the real Bitnami
      release) **and** `deployments/k8s/postgres-statefulset.yaml` (legacy manifest).
      Live STS confirmed carrying it (threshold 60). Survives redeploy now.

**P0 — host kubectl must point at the live API server.**
Kind remaps the API port on every Docker restart; a stale kubeconfig yields
`dial tcp 127.0.0.1:16443: connection refused`.
- [ ] One-liner recovery is documented and known to on-call:
      `kind export kubeconfig --name crm-phase3`. (Real cloud staging won't hit
      this, but the local dress-rehearsal cluster will — every restart.)

**P1 — secrets that gate a fully-green smoke.**
- [ ] `RECAPTCHA_SECRET_KEY` real value or test-bypass (else web-form stays 400 —
      the only remaining smoke warning).
- [ ] ESO/ClusterSecretStore projecting `crm/staging/*` (Gmail / Twilio / OpenAI).

**Gate to start Day 1 proper:** all four P0 boxes above checked, then
`./phase4/staging/deploy.sh --dry-run` against the live cluster is clean.

---

## 🏁 Final closure plan — 5 working days to "Phase 4 COMPLETE + Project Closed"

**Ruthlessly cut to the critical path.** Everything below is a *must-do live task*;
gold-plating (full E2E automation framework, bespoke load harness, extra dashboards)
is **explicitly out of scope** for closure — note it as Phase-5 backlog, don't build it.
Day-0 (migration runner + startupProbe, both proven on Kind) is **DONE**.

### Day 1 — Real cluster up + schema (Owner: DevOps/Infra) · P0
- [ ] `crm-staging` provisioned; `kubectl cluster-info` reachable.
- [ ] ESO + ClusterSecretStore applied; AWS Secrets Manager access verified.
- [ ] `./phase4/staging/deploy.sh --dry-run` clean, then `./phase4/staging/deploy.sh`
      (confirm **context + namespace** at the prompt).
- [ ] **`migrate-job` runs and completes** → `\dt`=10 tables, `pgcrypto=1`.
- [ ] **Exit:** all 7 deployments created; pods scheduling; DB schema present.

### Day 2 — Accounts + Kafka + green smoke (Owner: Backend + DevOps) · P0
*Two Phase-3 risks closed in one day; both are hard blockers for the gate.*
- [ ] Wire Gmail / Twilio / OpenAI + real `RECAPTCHA_SECRET_KEY` (`crm/staging/*`, T003).
- [ ] Kafka reachability: scenario-02 pre-check producer → consumer → DB
      (closes the Phase-3 "Kafka unreachable in-cluster" finding).
- [ ] `./phase4/staging/deploy.sh` then `./phase4/testing/e2e-smoke.sh --pf`.
- [ ] **Exit:** smoke **0 fail / 0 warn** (web-form → 202) **and** Kafka round-trips.

### Day 3 — Dress rehearsal (Owner: Tech Lead + on-call) · P1
- [ ] 4–6h live traffic; dry-run chaos scenarios **01 + 02** (the two highest-risk).
- [ ] **Exit:** 0 data loss; both scenarios auto-recover.
      **If not → fix, do NOT start the gate.** (This is the go/no-go for Day 4.)

### Day 4 — 24h gate (Owner: on-call, Tech Lead = Gate Lead) · P0
- [ ] Entry criteria `chaos-gate/24h-gate-plan.md` §2 all ✅; start clock.
- [ ] Inject scenarios on schedule (§4); record into `chaos-gate/gate-results.md`.
- [ ] **Exit:** clock reaches **T+24** with no unrecovered breach.

### Day 5 — Verdict + close (Owner: Tech Lead) · P0
- [ ] All **11/11** gate criteria PASS.
- [ ] Fill retro with **real numbers**; record verdict in `docs/signoff.md`.
- [ ] Flip score to **100/100**; tag release; **Project Closed.**

**Critical path = 5 days.** The only schedule risk is a Day-4 gate breach.

---

## 🔴 Rollback (any time smoke or a deploy is unhealthy)

```bash
./phase4/staging/rollback.sh          # all services, previous revision
./phase4/staging/rollback.sh api      # single service
```

## Buffer reminder

Critical path = **5 days**. Budget **+1–2 days for ONE gate reset** (Day-4 breach →
fix → restart the clock; expected, not failure). Realistic close: **5–7 days**.
Anything not on the path above is Phase-5 backlog — do not let it slip the close.
