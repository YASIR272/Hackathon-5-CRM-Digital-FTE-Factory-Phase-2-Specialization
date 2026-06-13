# 24-Hour Gate — On-Call Schedule (T087)

The Phase 3 24-hour production gate runs **six 4-hour shifts**. Every shift has a
named **primary** and **secondary** on-call. The primary drives; the secondary is
the L1→L2 escalation target (`docs/oncall-playbook.md#l1--l2-secondary-on-call`)
and runs the handoff hand-over at shift end.

> Fill the `Primary` / `Secondary` columns before the run starts. The pre-flight
> checklist (T083, §7) blocks the gate until every shift has both names confirmed.

| | |
|---|---|
| **Gate date** | `__________` |
| **T+0 (start)** | `__________` |
| **T+24h (end)** | `__________` |
| **Run coordinator** | `__________` |
| **War-room channel** | `#phase3-24h-gate` |
| **Pager policy** | primary pages first; auto-escalates to secondary after 5 min unACKed |

---

## Shift Grid

All offsets are relative to **T+0**. Scheduled chaos escalations are called out
so the owning shift expects them.

| Shift | Window (from T+0) | Primary | Secondary | Scheduled events in window |
|-------|-------------------|---------|-----------|----------------------------|
| **1** | T+0h → T+4h   | `__________` | `__________` | T+0h: continuous pod-kill + API-throttle begin |
| **2** | T+4h → T+8h   | `__________` | `__________` | — (baseline chaos only) |
| **3** | T+8h → T+12h  | `__________` | `__________` | hands off **into** the T+12h rolling restart |
| **4** | T+12h → T+16h | `__________` | `__________` | **T+12h: rolling restart** (kafka rebalance + `kubectl rollout restart`) |
| **5** | T+16h → T+20h | `__________` | `__________` | **T+18h: secret rotation** (SC-018, zero auth failures) |
| **6** | T+20h → T+24h | `__________` | `__________` | T+24h: stop traffic, generate scorecard, hand to spot-check |

**Staffing rule**: 6 distinct engineers minimum. No engineer is primary on two
consecutive shifts. The run coordinator is not counted in the rotation (they
float across all 24h).

---

## Per-Shift Responsibilities

The primary, for the full 4-hour window:

1. Keep the **channel-health** + **api-slo** Grafana dashboards on the on-call display.
2. Watch the live scorecard emission (every 5 min, T088) — flag any criterion trending red.
3. ACK pages within 5 min; triage per `docs/oncall-playbook.md#incident-response-process`.
4. **Never patch forward** during a failing milestone — escalate to the coordinator; a failed gate is rolled back and re-run (Constitution Principle III).
5. Log every notable event (with `correlation_id` + timestamp) in the war-room channel for the chaos-test report timeline.

The secondary:

- Is reachable for the entire window (L2 target).
- Runs the **handoff** at shift end (below) and confirms the next primary is online.

---

## Handoff Checklist (run at every shift boundary)

The outgoing primary and incoming primary complete this together. **Every handoff
references the runbook** (`docs/runbook.md`) so the incoming primary knows where the
channel cheat-sheets are.

- ⬜ Incoming primary is online, authenticated to `staging-24h`, and has pager access.
- ⬜ Scorecard status walked through criterion-by-criterion (which are green / at-risk).
- ⬜ Open incidents handed over with `correlation_id`, current state, and next step.
- ⬜ Any active alert silences listed with their expiry (`docs/oncall-playbook.md#alert-suppression`).
- ⬜ Upcoming scheduled chaos events in the next window called out (see grid).
- ⬜ Current DLQ depth + consumer lag noted (baseline for the incoming shift).
- ⬜ Runbook + playbook links re-posted in the war-room channel for the new shift.
- ⬜ Outgoing primary records handoff time + state snapshot in the war-room channel.

> A handoff is not complete until the incoming primary explicitly **acknowledges**
> ownership in the channel. If the incoming primary is unreachable, the secondary
> covers and the coordinator is paged.

---

## Escalation Quick Reference

| Need | Who | Where |
|------|-----|-------|
| L1 → L2 | shift secondary | `docs/oncall-playbook.md#l1--l2-secondary-on-call` |
| L2 → Architect | architect on record | `docs/oncall-playbook.md#l2--architect` |
| SEV-1 (gate-threatening) | coordinator + architect | `docs/oncall-playbook.md#emergency-escalation-sev-1` |
| Abort decision | run coordinator only | Constitution Principle III — fresh run, no mid-flight patch |

---

*Schedule T087 · Phase 3 24-hour gate · archive the completed grid (with real names + actual handoff times) alongside the run artifacts at `docs/artifacts/24h-run-<date>/`.*
