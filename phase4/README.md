# Phase 4 — Staging Deployment & Production Gate

**Owner:** Technical Lead
**Status:** ✅ **PROJECT CLOSED — `v1.0.0` — 82/100 (2026-06-13).** Local Kind validation
**re-confirmed at close**: `deploy.sh --verify-only` healthy · `e2e-smoke.sh --pf` **7/7** ·
`local-validation.sh` **46/0/1** · **291 tests pass / 2 skip**. Remaining 18 pts (real EKS
cluster + 24h gate) are a production-readiness milestone, carried forward.
See `../docs/PROJECT-CLOSURE-REPORT.md` and `docs/status/session-2026-06-13.md`.
**Predecessor:** Phase 3 Integration (BUILD-COMPLETE; see `../docs/phase3-to-phase4-transition.md`)

---

## Purpose

Phase 3 delivered a **build-complete** integration platform: all code, tests, migrations,
manifests, and local validation pass on a local Kind cluster. The 20 remaining Phase 3
tasks are **operational** — they cannot be closed without live infrastructure.

**Phase 4 is where that operational work happens.** It takes the system from
"works on my Kind cluster" to "proven on staging, gated for production."

---

## Folder Map

| Folder        | Purpose                                                                 |
|---------------|-------------------------------------------------------------------------|
| `staging/`    | Staging deployment manifests, kustomize overlays, values, deploy scripts |
| `chaos-gate/` | 24-hour production gate plans, chaos scenarios, on-call runbooks          |
| `docs/`       | Phase 4 roadmap, checklists, status reports, sign-off records             |
| `testing/`    | Full E2E + load test scripts and smoke-test definitions                  |

Each folder carries its own `README.md` describing expected contents and conventions.

---

## Relationship to Existing Phase 3 Assets

Phase 4 **extends, does not duplicate**, Phase 3 work:

- K8s base + overlays already live in `../deployments/k8s/` — Phase 4 `staging/`
  holds the *delta* (deploy automation, staging values, promotion scripts), and
  references the canonical base rather than copying it.
- 24h gate scaffolding (`../docs/24h-*.md`, `../docs/oncall-playbook.md`) already
  exists — Phase 4 `chaos-gate/` operationalizes it into a runnable plan.
- Test suites (282 passing unit/integration) live under `../tests/` and per-service
  dirs — Phase 4 `testing/` adds the *live* E2E + load layer.

---

## Entry Point

Start with **[`docs/phase4-roadmap.md`](docs/phase4-roadmap.md)** for timelines,
priorities, and the work breakdown.
