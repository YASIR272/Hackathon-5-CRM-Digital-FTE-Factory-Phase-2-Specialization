# phase4/chaos-gate

The **24-hour production gate** — the operational hurdle Phase 3 could not clear
locally. This folder turns the existing Phase 3 gate scaffolding
(`../../docs/24h-*.md`, `../../docs/oncall-playbook.md`) into a runnable plan with
chaos scenarios and pass/fail criteria.

## What lives here

| File                  | Purpose                                                              |
|-----------------------|---------------------------------------------------------------------|
| `24h-gate-plan.md`    | The master gate plan: criteria, timeline, roles, sign-off           |
| `scenarios/`          | One file per chaos scenario (pod kill, broker loss, DB failover, …) |
| `runbooks/`           | Step-by-step recovery runbooks referenced by scenarios              |
| `gate-results.md`     | Filled in **during** the gate — observed metrics + verdicts         |

## How the gate works

1. **Pre-flight** — `../../docs/24h-preflight-checklist.md` must be 100% green.
2. **Start clock** — 24h continuous window under representative load
   (driven by `../testing/`).
3. **Inject chaos** — run scenarios from `scenarios/` at scheduled intervals.
4. **Observe** — SLOs tracked via the Phase 3 observability stack (Prometheus
   /metrics, Grafana dashboards).
5. **Verdict** — every success criterion in `24h-gate-plan.md` must pass.
   Any unrecovered SLO breach = gate failure → fix → restart clock.

## Conventions

- **Chaos is scripted and logged**, never ad-hoc. Each scenario states its
  hypothesis, blast radius, kill switch, and expected recovery time.
- **On-call owns the gate.** Schedule lives in
  `../../docs/24h-oncall-schedule.md`; escalation in
  `../../docs/oncall-playbook.md`.
- **No silent failures.** A scenario that does not produce an observable signal
  is a failed scenario.
